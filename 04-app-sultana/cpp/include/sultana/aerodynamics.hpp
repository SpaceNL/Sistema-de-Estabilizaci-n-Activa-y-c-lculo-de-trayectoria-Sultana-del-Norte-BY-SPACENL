#pragma once

#include "sultana/types.hpp"

#include <array>

namespace sultana {

struct SurfaceLoad {
  Vec3 force_body_n{Vec3::Zero()};
  Vec3 moment_body_nm{Vec3::Zero()};
};

[[nodiscard]] SurfaceLoad surface_normal_load(
    const AerodynamicSurface& surface,
    double dynamic_pressure_pa,
    double reference_area_m2,
    double cg_axial_m,
    double alpha_pitch_rad,
    double alpha_yaw_rad);

[[nodiscard]] SurfaceLoad canard_control_load(
    double dynamic_pressure_pa,
    double canard_area_m2,
    double canard_cl_alpha_per_rad,
    double canard_cp_axial_m,
    double cg_axial_m,
    const std::array<double, 4>& deflections_rad);

} // namespace sultana
