#include "sultana/simulation.hpp"
#include "sultana/aerodynamics.hpp"
#include "sultana/attitude_controller.hpp"
#include "../../../03-firmware-esp32/CanardLimits.h"

#include <catch2/catch_test_macros.hpp>
#include <catch2/catch_approx.hpp>
#include <algorithm>
#include <cmath>

using namespace sultana;

TEST_CASE("Arduino canard commands accept the boundary and clamp beyond it") {
  REQUIRE(canardAngleWithinLimit(-20.0f));
  REQUIRE(canardAngleWithinLimit(20.0f));
  REQUIRE_FALSE(canardAngleWithinLimit(-20.01f));
  REQUIRE_FALSE(canardAngleWithinLimit(20.01f));
  REQUIRE(limitCanardAngleDeg(-25.0f) == Catch::Approx(-20.0f));
  REQUIRE(limitCanardAngleDeg(25.0f) == Catch::Approx(20.0f));
}

TEST_CASE("simulation emits deterministic normalized quaternion telemetry") {
  SimulationConfig config;
  config.duration_s = 0.1;
  config.vehicle.thrust_curve = {{0.0, 0.0}, {0.05, 50.0}, {0.1, 0.0}};
  const auto a = SimulationEngine{config}.run();
  const auto b = SimulationEngine{config}.run();
  REQUIRE_FALSE(a.samples.empty());
  REQUIRE(a.samples.size() == b.samples.size());
  const auto& q = a.samples.back().quaternion;
  REQUIRE(std::sqrt(q.w*q.w + q.x*q.x + q.y*q.y + q.z*q.z) == Catch::Approx(1.0).margin(1e-10));
  REQUIRE(a.samples.back().position_enu_m.z() == Catch::Approx(b.samples.back().position_enu_m.z()));
}

TEST_CASE("unapproved model cannot become a flight prediction") {
  SimulationConfig config;
  config.duration_s = 0.01;
  config.request_flight_prediction = true;
  const auto result = SimulationEngine{config}.run();
  REQUIRE_FALSE(result.flight_prediction_allowed);
  REQUIRE(result.classification == "preliminary_analysis");
}

TEST_CASE("calibrated mass curve replaces the linear propellant approximation") {
  SimulationConfig config;
  config.duration_s = 0.9;
  config.telemetry_period_s = 0.1;
  config.vehicle.thrust_curve = {{0.0, 100.0}, {1.0, 100.0}};
  config.vehicle.mass_curve = {{0.0, 0.25, 0.72, Vec3{0.028, 0.25, 0.25}}, {1.0, 0.0, 0.63, Vec3{0.025, 0.22, 0.22}}};
  const auto result = SimulationEngine{config}.run();
  REQUIRE(result.samples.front().mass_kg == Catch::Approx(1.45));
  REQUIRE(result.samples.back().mass_kg < 1.25);
  REQUIRE(result.samples.back().cg_m < result.samples.front().cg_m);
}

TEST_CASE("rail and sensor telemetry are exposed to the flight model") {
  SimulationConfig config;
  config.duration_s = 1.0;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {1.0, 120.0}};
  config.rail.length_m = 0.2;
  config.sensors.barometer_noise_std_m = 2.0;
  const auto result = SimulationEngine{config}.run();
  REQUIRE(std::find(result.events.begin(), result.events.end(), "rail_exit") != result.events.end());
  REQUIRE_FALSE(result.samples.back().on_rail);
  REQUIRE(result.samples.back().barometer_altitude_agl_m != Catch::Approx(result.samples.back().altitude_agl_m));
}

TEST_CASE("surface moment is the cross product of physical arm and force") {
  const AerodynamicSurface fins{8.0, 0.75};
  const auto load = surface_normal_load(fins, 500.0, 0.002, 0.45, 0.05, -0.03);
  const Vec3 expected_arm{0.45 - 0.75, 0.0, 0.0};

  REQUIRE(load.moment_body_nm.isApprox(expected_arm.cross(load.force_body_n), 1e-12));
}

TEST_CASE("separated surface loads add without coefficient double counting") {
  const std::array<AerodynamicSurface, 3> surfaces{{
      {2.0, 0.12}, {8.0, 0.72}, {4.0, 0.35},
  }};
  Vec3 force = Vec3::Zero();
  for (const auto& surface : surfaces) {
    force += surface_normal_load(surface, 400.0, 0.002, 0.45, 0.04, 0.0).force_body_n;
  }

  REQUIRE(std::abs(force.z()) == Catch::Approx(400.0 * 0.002 * 14.0 * 0.04));
}

TEST_CASE("canard control moment uses the imported canard CP") {
  const std::array<double, 4> deflections{0.1, 0.0, -0.1, 0.0};
  const auto load = canard_control_load(600.0, 0.001, 2.5, 0.30, 0.50, deflections);
  const Vec3 expected_arm{0.50 - 0.30, 0.0, 0.0};

  REQUIRE(load.force_body_n.norm() > 0.0);
  REQUIRE(load.moment_body_nm.isApprox(expected_arm.cross(load.force_body_n), 1e-12));
}

TEST_CASE("direction error is continuous at vertical orientation") {
  const double half = std::sqrt(0.5);
  Quaternion vertical{half, 0.0, -half, 0.0};
  const Vec3 target{0.0, 0.0, 1.0};
  const Vec3 exact = direction_error_body(vertical, target);
  vertical.z = 1e-7;
  vertical.normalize();
  const Vec3 perturbed = direction_error_body(vertical, target);

  REQUIRE(exact.norm() < 1e-10);
  REQUIRE(perturbed.norm() < 1e-5);
}

TEST_CASE("vertical launch does not saturate canards at the Euler singularity") {
  SimulationConfig config;
  config.duration_s = 0.25;
  config.telemetry_period_s = 0.005;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {0.25, 120.0}};
  config.environment.mean_wind_enu_mps.setZero();
  config.environment.turbulence_intensity_mps = 0.0;
  const auto result = SimulationEngine{config}.run();
  double maximum_deflection = 0.0;
  for (const auto& sample : result.samples) {
    for (const double value : sample.canard_deflection_rad) {
      maximum_deflection = std::max(maximum_deflection, std::abs(value));
    }
  }

  REQUIRE(maximum_deflection < 1e-6);
}

TEST_CASE("saturated canard control uses the full twenty degree travel") {
  SimulationConfig config;
  config.duration_s = 0.03;
  config.telemetry_period_s = 0.001;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {0.03, 120.0}};
  config.vehicle.canard_command_delay_s = 0.0;
  config.vehicle.max_canard_rate_rad_s = 1000.0;
  config.controller.kp = 100.0;
  config.controller.ki = 0.0;
  config.controller.kd = 0.0;
  config.controller.target_pitch_rad = 0.0;

  const auto result = SimulationEngine{config}.run();
  double maximum_deflection = 0.0;
  for (const auto& sample : result.samples) {
    for (const double angle : sample.canard_deflection_rad) {
      maximum_deflection = std::max(maximum_deflection, std::abs(angle));
      REQUIRE(std::abs(angle) <= Catch::Approx(0.3490658503988659).margin(1e-12));
    }
  }

  REQUIRE(maximum_deflection == Catch::Approx(0.3490658503988659).margin(1e-12));
}

TEST_CASE("canard mounting offsets cannot bypass the twenty degree travel limit") {
  SimulationConfig config;
  config.duration_s = 0.03;
  config.telemetry_period_s = 0.001;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {0.03, 120.0}};
  config.vehicle.canard_command_delay_s = 0.0;
  config.vehicle.max_canard_rate_rad_s = 1000.0;
  config.vehicle.canard_mount_offset_rad = {0.2, 0.2, -0.2, -0.2};
  config.controller.kp = 100.0;
  config.controller.ki = 0.0;
  config.controller.kd = 0.0;
  config.controller.target_pitch_rad = 0.0;

  const auto result = SimulationEngine{config}.run();
  for (const auto& sample : result.samples) {
    for (const double angle : sample.canard_deflection_rad) {
      REQUIRE(std::abs(angle) <= Catch::Approx(0.3490658503988659).margin(1e-12));
    }
  }
}

namespace {
void require_recovery_events_in_order(const SimulationResult& result) {
  const auto command = std::find(result.events.begin(), result.events.end(), "recovery_commanded");
  const auto start = std::find(result.events.begin(), result.events.end(), "recovery_deployment_started");
  const auto inflated = std::find(result.events.begin(), result.events.end(), "recovery_fully_inflated");
  REQUIRE(command != result.events.end());
  REQUIRE(start != result.events.end());
  REQUIRE(inflated != result.events.end());
  REQUIRE(command < start);
  REQUIRE(start < inflated);
}
} // namespace

TEST_CASE("ejection recovery starts after burnout plus configured delay") {
  SimulationConfig config;
  config.duration_s = 3.0;
  config.telemetry_period_s = 0.01;
  config.vehicle.burn_time_s = 1.0;
  config.vehicle.recovery_mode = RecoveryMode::Ejection;
  config.vehicle.parachute_deploy_delay_s = 1.2;
  config.vehicle.parachute_inflation_time_s = 0.2;
  config.vehicle.thrust_curve = {{0.0, 100.0}, {1.0, 100.0}, {1.01, 0.0}};
  const auto result = SimulationEngine{config}.run();
  const auto deployed = std::find_if(result.samples.begin(), result.samples.end(),
      [](const auto& sample) { return sample.parachute_deployed; });

  REQUIRE(deployed != result.samples.end());
  REQUIRE(deployed->time_s == Catch::Approx(2.2).margin(0.03));
  require_recovery_events_in_order(result);
}

TEST_CASE("apogee recovery commands after the vertical velocity reverses") {
  SimulationConfig config;
  config.duration_s = 12.0;
  config.telemetry_period_s = 0.01;
  config.rail.length_m = 0.1;
  config.vehicle.burn_time_s = 0.6;
  config.vehicle.recovery_mode = RecoveryMode::Apogee;
  config.vehicle.parachute_deploy_delay_s = 0.1;
  config.vehicle.parachute_inflation_time_s = 0.2;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {0.6, 120.0}, {0.61, 0.0}};
  const auto result = SimulationEngine{config}.run();
  const auto deployed = std::find_if(result.samples.begin(), result.samples.end(),
      [](const auto& sample) { return sample.parachute_deployed; });

  REQUIRE(deployed != result.samples.end());
  REQUIRE(deployed->velocity_enu_mps.z() < 0.0);
  require_recovery_events_in_order(result);
}

TEST_CASE("altitude recovery triggers only while descending through threshold") {
  SimulationConfig config;
  config.duration_s = 12.0;
  config.telemetry_period_s = 0.01;
  config.rail.length_m = 0.1;
  config.vehicle.burn_time_s = 0.6;
  config.vehicle.recovery_mode = RecoveryMode::Altitude;
  config.vehicle.recovery_altitude_agl_m = 25.0;
  config.vehicle.parachute_deploy_delay_s = 0.1;
  config.vehicle.parachute_inflation_time_s = 0.2;
  config.vehicle.thrust_curve = {{0.0, 120.0}, {0.6, 120.0}, {0.61, 0.0}};
  const auto result = SimulationEngine{config}.run();
  const auto deployed = std::find_if(result.samples.begin(), result.samples.end(),
      [](const auto& sample) { return sample.parachute_deployed; });

  REQUIRE(deployed != result.samples.end());
  REQUIRE(deployed->velocity_enu_mps.z() < 0.0);
  REQUIRE(deployed->altitude_agl_m <= 25.5);
  require_recovery_events_in_order(result);
}

TEST_CASE("vehicle without canards has zero controller and canard loads") {
  SimulationConfig config;
  config.duration_s = 0.35;
  config.telemetry_period_s = 0.005;
  config.rail.length_m = 0.05;
  config.vehicle.thrust_curve = {{0.0, 150.0}, {0.35, 150.0}};
  config.vehicle.canards_present = false;
  config.vehicle.correction_enabled = false;
  config.vehicle.canard_area_m2 = 0.0012;
  config.vehicle.canard_surface = {9.0, 0.35};
  config.vehicle.canard_mount_offset_rad = {0.1, -0.1, 0.1, -0.1};
  config.environment.mean_wind_enu_mps = {2.0, 0.0, 0.0};

  const auto result = SimulationEngine{config}.run();

  REQUIRE_FALSE(result.samples.empty());
  for (const auto& sample : result.samples) {
    REQUIRE(sample.canard_lift_n == Catch::Approx(0.0).margin(1e-12));
    REQUIRE(sample.pid_output.norm() == Catch::Approx(0.0).margin(1e-12));
    for (const double angle : sample.canard_deflection_rad) {
      REQUIRE(angle == Catch::Approx(0.0).margin(1e-12));
    }
  }
}

TEST_CASE("absent canards contribute no passive aerodynamic force or moment") {
  SimulationConfig with_stale_surface;
  with_stale_surface.duration_s = 0.45;
  with_stale_surface.telemetry_period_s = 0.01;
  with_stale_surface.rail.length_m = 0.05;
  with_stale_surface.vehicle.thrust_curve = {{0.0, 150.0}, {0.45, 150.0}};
  with_stale_surface.vehicle.canards_present = false;
  with_stale_surface.vehicle.correction_enabled = false;
  with_stale_surface.vehicle.canard_surface = {30.0, 0.30};
  with_stale_surface.environment.mean_wind_enu_mps = {3.0, 0.0, 0.0};
  auto without_surface = with_stale_surface;
  without_surface.vehicle.canard_surface = {};

  const auto stale_result = SimulationEngine{with_stale_surface}.run();
  const auto clean_result = SimulationEngine{without_surface}.run();

  REQUIRE_FALSE(stale_result.samples.empty());
  REQUIRE(stale_result.samples.back().position_enu_m.isApprox(
      clean_result.samples.back().position_enu_m, 1e-10));
  REQUIRE(stale_result.samples.back().omega_body_rad_s.isApprox(
      clean_result.samples.back().omega_body_rad_s, 1e-10));
}
