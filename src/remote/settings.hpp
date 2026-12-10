#pragma once

#include <cstdlib>
#include <filesystem>
#include <string>

namespace codex_rc {
inline const char *rc_env(const std::string &name)
{
    if (const char *value = std::getenv(("CODEX_RC_" + name).c_str())) return value;
    return std::getenv(("AGENT_RC_" + name).c_str());
}

inline std::filesystem::path existing_or_current(const std::filesystem::path &current,
                                                 const std::filesystem::path &legacy)
{
    std::error_code error;
    if (!std::filesystem::exists(current, error) && !error && std::filesystem::exists(legacy, error)) return legacy;
    return current;
}
}  // namespace codex_rc
