#pragma once

#include <string>
#include <vector>
#include <sys/types.h>

namespace codex_rc {
// The LVGL timer services the chosen transport over a private, non-blocking stream.
class Link {
public:
    ~Link();
    Link()                        = default;
    Link(const Link &)            = delete;
    Link &operator=(const Link &) = delete;
    static bool valid_host(const std::string &host);
    static bool valid_code(const std::string &code);
    bool start_paired(const std::string &code, const std::string &address, std::string &error);
    bool start(const std::string &host, std::string &error);
    void close();
    bool connected() const
    {
        return fd_ >= 0;
    }
    bool send(std::string line);
    bool poll(std::vector<std::string> &lines, std::string &error);

private:
    bool spawn(std::vector<std::string> args, std::string &error);
    int fd_ = -1, stderr_ = -1;
    pid_t child_ = -1;
    std::string inbound_, outbound_, diagnostic_;
};
}  // namespace codex_rc
