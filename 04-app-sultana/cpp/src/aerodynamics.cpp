#include "sultana/aerodynamics.hpp"

#include <algorithm>

namespace sultana {
namespace {

SurfaceLoad load_at_axial_position(const Vec3& force_body_n, double cp_axial_m, double cg_axial_m) {
  const Vec3 arm_from_cg_to_cp{cg_axial_m - cp_axial_m, 0.0, 0.0};
  return {force_body_n, arm_from_cg_to_cp.cross(force_body_n)};
}

} // namespace

SurfaceLoad surface_normal_load(
    const AerodynamicSurface& surface,
    double dynamic_pressure_pa,
    double reference_area_m2,
    double cg_axial_m,
    double alpha_pitch_rad,
    double alpha_yaw_rad) {
  const double gain = std::max(0.0, dynamic_pressure_pa) *
                      std::max(0.0, reference_area_m2) *
                      std::max(0.0, surface.cn_alpha_per_rad);
  const Vec3 force_body_n{
      0.0,
      -gain * alpha_yaw_rad,
      gain * alpha_pitch_rad,
  };
  return load_at_axial_position(force_body_n, surface.cp_axial_m, cg_axial_m);
}

SurfaceLoad canard_control_load(
    double dynamic_pressure_pa,
    double canard_area_m2,
    double canard_cl_alpha_per_rad,
    double canard_cp_axial_m,
    double cg_axial_m,
    const std::array<double, 4>& deflections_rad) {
  const double pitch_deflection = 0.5 * (deflections_rad[0] - deflections_rad[2]);
  const double yaw_deflection = 0.5 * (deflections_rad[1] - deflections_rad[3]);
  const double gain = std::max(0.0, dynamic_pressure_pa) *
                      std::max(0.0, canard_area_m2) *
                      std::max(0.0, canard_cl_alpha_per_rad);
  const Vec3 force_body_n{0.0, gain * yaw_deflection, -gain * pitch_deflection};
  return load_at_axial_position(force_body_n, canard_cp_axial_m, cg_axial_m);
}

} // namespace sultana
