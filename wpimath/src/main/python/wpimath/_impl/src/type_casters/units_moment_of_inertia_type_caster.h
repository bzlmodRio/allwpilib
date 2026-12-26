#pragma once

#include "wpi/units/moment_of_inertia.hpp"

namespace pybind11 {
namespace detail {
template <> struct handle_type_name<wpi::units::kilogram_square_meter_t> {
  static constexpr auto name = _("wpimath.units.kilogram_square_meters");
};

template <> struct handle_type_name<wpi::units::kilogram_square_meters> {
  static constexpr auto name = _("wpimath.units.kilogram_square_meters");
};

template <> struct handle_type_name<wpi::units::pound_square_inch_t> {
  static constexpr auto name = _("wpimath.units.pound_square_inches");
};

template <> struct handle_type_name<wpi::units::pound_square_inches> {
  static constexpr auto name = _("wpimath.units.pound_square_inches");
};

} // namespace detail
} // namespace pybind11

#include "_units_base_type_caster.h"
