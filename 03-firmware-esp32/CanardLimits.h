#pragma once

// Common mechanical limit for diagnosis, flight control and native testing.
constexpr float CANARD_DEFLECTION_LIMIT_DEG = 20.0f;

constexpr bool canardAngleWithinLimit(float angleDeg) {
  return angleDeg >= -CANARD_DEFLECTION_LIMIT_DEG &&
         angleDeg <= CANARD_DEFLECTION_LIMIT_DEG;
}

constexpr float limitCanardAngleDeg(float angleDeg) {
  return angleDeg < -CANARD_DEFLECTION_LIMIT_DEG
             ? -CANARD_DEFLECTION_LIMIT_DEG
             : (angleDeg > CANARD_DEFLECTION_LIMIT_DEG
                    ? CANARD_DEFLECTION_LIMIT_DEG
                    : angleDeg);
}
