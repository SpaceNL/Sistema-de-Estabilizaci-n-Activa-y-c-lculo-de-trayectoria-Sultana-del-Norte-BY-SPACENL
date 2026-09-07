#include "sultana/attitude_controller.hpp"

namespace sultana {

Vec3 direction_error_body(
    const Quaternion& q_body_to_enu,
    const Vec3& target_direction_enu) {
  const double norm = target_direction_enu.norm();
  if (norm <= 1e-12) return Vec3::Zero();
  const Vec3 target_body =
      q_body_to_enu.to_rotation_matrix().transpose() *
      (target_direction_enu / norm);
  return Vec3::UnitX().cross(target_body);
}

} // namespace sultana
