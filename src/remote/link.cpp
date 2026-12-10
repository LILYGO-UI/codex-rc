#include "remote/link.hpp"
#include "remote/model.hpp"
#include "remote/settings.hpp"
#include <algorithm>
#include <cerrno>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <spawn.h>
#include <json-c/json.h>
#include <filesystem>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
namespace codex_rc {
namespace {
bool nonblocking(int fd)
{
    int flags = fcntl(fd, F_GETFL);
    return flags >= 0 && fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0;
}
bool alpha_num(char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9');
}
}  // namespace
bool Link::valid_host(const std::string &host)
{
    return !host.empty() && host.size() <= 160 && alpha_num(host.front()) &&
           std::all_of(host.begin(), host.end(),
                       [](char c) { return alpha_num(c) || c == '-' || c == '_' || c == '.' || c == '@'; });
}
Link::~Link()
{
    close();
}
void Link::close()
{
    if (fd_ >= 0) ::close(fd_);
    if (stderr_ >= 0) ::close(stderr_);
    fd_ = stderr_ = -1;
    if (child_ > 0) {
        // The transport child belongs to this UI session.
        ::kill(child_, SIGKILL);
        while (waitpid(child_, nullptr, 0) < 0 && errno == EINTR) {
        }
        child_ = -1;
    }
    inbound_.clear();
    outbound_.clear();
    diagnostic_.clear();
}
bool Link::start(const std::string &host, std::string &error)
{
    close();
    if (!valid_host(host)) {
        error = "Enter an SSH alias or user@host.";
        return false;
    }
    std::vector<std::string> args{"ssh",
                                  "-T",
                                  "-o",
                                  "BatchMode=yes",
                                  "-o",
                                  "StrictHostKeyChecking=yes",
                                  "-o",
                                  "ForwardAgent=no",
                                  "-o",
                                  "ClearAllForwardings=yes",
                                  "-o",
                                  "ConnectTimeout=8",
                                  "-o",
                                  "ServerAliveInterval=10",
                                  "-o",
                                  "ServerAliveCountMax=2",
                                  "--",
                                  host,
                                  "if [ -x \"$HOME/.local/bin/codex-rc\" ]; then "
                                  "exec \"$HOME/.local/bin/codex-rc\" bridge; fi; "
                                  "if [ -x \"$HOME/.local/bin/codex-rc-bridge\" ]; then "
                                  "exec \"$HOME/.local/bin/codex-rc-bridge\"; fi; exec \"$HOME/.local/bin/agent-rc-bridge\""};
#ifdef CODEX_RC_SIMULATOR
    if (const char *local = rc_env("LOCAL_BRIDGE"); local && local[0] == '/') {
        args = {local};
        if (std::filesystem::path(local).filename() == "codex-rc") args.emplace_back("bridge");
    }
#endif
    return spawn(std::move(args), error);
}
bool Link::valid_code(const std::string &code)
{
    return code.size() == pair_code_length &&
           std::all_of(code.begin(), code.end(), [](char c) { return c >= '0' && c <= '9'; });
}
bool Link::start_paired(const std::string &code, const std::string &address, std::string &error)
{
    std::string python = "/usr/bin/python3";
#ifdef CODEX_RC_SIMULATOR
    if (const char *home = std::getenv("HOME")) {
        const char *xdg = std::getenv("XDG_DATA_HOME");
        const auto data = xdg && *xdg ? std::filesystem::path(xdg) : std::filesystem::path(home) / ".local/share";
        const auto installed = existing_or_current(data / "lilygo-codex-rc/venv/bin/python",
                                                   data / "lilygo-agent-rc/venv/bin/python");
        if (::access(installed.c_str(), X_OK) == 0) python = installed.string();
    }
    if (const char *override = rc_env("PAIR_PYTHON"); override && *override == '/') python = override;
#endif
    std::vector<std::string> args{python, "-I", "-B", CODEX_RC_PAIR_HELPER};
#ifdef CODEX_RC_SIMULATOR
    if (const char *stub = std::getenv("CODEX_RC_TEST_PAIR_PEER"); stub && *stub == '/') args = {stub};
#endif
    if (!spawn(std::move(args), error)) return false;
    // The short-lived code is sent only over the local socket, never in argv.
    auto *message = json_object_new_object();
    json_object_object_add(message, "op", json_object_new_string(code.empty() ? "reconnect" : "pair"));
    json_object_object_add(message, "address", json_object_new_string(address.c_str()));
    if (!code.empty()) json_object_object_add(message, "code", json_object_new_string(code.c_str()));
    const bool ok = send(json_object_to_json_string_ext(message, JSON_C_TO_STRING_PLAIN));
    json_object_put(message);
    if (!ok) {
        close();
        error = "Could not start pairing.";
    }
    return ok;
}
bool Link::spawn(std::vector<std::string> args, std::string &error)
{
    close();
    int pair[2], diag[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, pair) != 0) {
        error = strerror(errno);
        return false;
    }
    if (pipe(diag) != 0) {
        error = strerror(errno);
        ::close(pair[0]);
        ::close(pair[1]);
        return false;
    }
    fd_     = pair[0];
    stderr_ = diag[0];
#ifdef SO_NOSIGPIPE
    int one = 1;
    setsockopt(fd_, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
#endif
    posix_spawn_file_actions_t actions;
    int code = posix_spawn_file_actions_init(&actions);
    if (code == 0) {
        if (!(nonblocking(fd_) && nonblocking(stderr_))) code = errno;
        if (!code) code = posix_spawn_file_actions_adddup2(&actions, pair[1], STDIN_FILENO);
        if (!code) code = posix_spawn_file_actions_adddup2(&actions, pair[1], STDOUT_FILENO);
        if (!code) code = posix_spawn_file_actions_adddup2(&actions, diag[1], STDERR_FILENO);
        for (int fd : {pair[0], pair[1], diag[0], diag[1]})
            if (!code && fd > STDERR_FILENO) code = posix_spawn_file_actions_addclose(&actions, fd);
        std::vector<char *> argv;
        for (auto &arg : args) argv.push_back(arg.data());
        argv.push_back(nullptr);
        pid_t pid = -1;
        if (!code) code = posix_spawnp(&pid, argv[0], &actions, nullptr, argv.data(), environ);
        if (!code) child_ = pid;
        posix_spawn_file_actions_destroy(&actions);
    }
    ::close(pair[1]);
    ::close(diag[1]);
    if (code) {
        error = strerror(code);
        close();
        return false;
    }
    return true;
}
bool Link::send(std::string line)
{
    if (!connected() || line.size() > 65534 || outbound_.size() > 65536) return false;
    outbound_ += line;
    outbound_ += '\n';
    return true;
}
bool Link::poll(std::vector<std::string> &lines, std::string &error)
{
    if (!connected()) return false;
    char buffer[8192];
    ssize_t count;
    while ((count = ::read(stderr_, buffer, sizeof(buffer))) > 0) {
        diagnostic_.append(buffer, static_cast<std::size_t>(count));
        if (diagnostic_.size() > 2048) diagnostic_.erase(0, diagnostic_.size() - 2048);
    }
    if (!outbound_.empty()) {
#ifdef MSG_NOSIGNAL
        constexpr int flags = MSG_NOSIGNAL;
#else
        constexpr int flags = 0;
#endif
        count = ::send(fd_, outbound_.data(), outbound_.size(), flags);
        if (count > 0)
            outbound_.erase(0, static_cast<std::size_t>(count));
        else if (count < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
            error = strerror(errno);
            return false;
        }
    }
    for (int batch = 0; batch < 12; ++batch) {
        count = ::read(fd_, buffer, sizeof(buffer));
        if (count == 0 || (count < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
            error = diagnostic_.empty() ? "Disconnected. Check the sharing service on your computer." : diagnostic_;
            return false;
        }
        if (count < 0) break;
        inbound_.append(buffer, static_cast<std::size_t>(count));
        if (inbound_.size() > 2 * 1024 * 1024) {
            error = "The response from your computer is too large.";
            return false;
        }
        std::size_t end;
        while ((end = inbound_.find('\n')) != std::string::npos) {
            lines.emplace_back(inbound_.substr(0, end));
            inbound_.erase(0, end + 1);
        }
    }
    return true;
}
}  // namespace codex_rc
