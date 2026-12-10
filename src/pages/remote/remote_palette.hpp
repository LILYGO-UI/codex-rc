#pragma once

namespace codex_rc::palette {
// Opaque foregrounds for secondary copy, connection/focus, and warnings.
inline constexpr unsigned muted = 0x53616c, link = 0x116154, warning = 0x854b16;
// Opaque surfaces for connection feedback and warnings, and the terminal prompt on dark.
inline constexpr unsigned link_surface = 0xe4f3ed, warning_surface = 0xffefdb, terminal_signal = 0xabebcf;
}  // namespace codex_rc::palette
