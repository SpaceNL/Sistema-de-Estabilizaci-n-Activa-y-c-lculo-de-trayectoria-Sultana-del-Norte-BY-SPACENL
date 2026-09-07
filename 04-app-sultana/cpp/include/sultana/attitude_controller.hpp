#pragma once

#include "sultana/types.hpp"

namespace sultana {

[[nodiscard]] Vec3 direction_error_body(
    const Quaternion& q_body_to_enu,
    const Vec3& target_direction_enu);

} // namespace sultana
