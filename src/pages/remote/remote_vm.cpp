#include "pages/remote/remote_vm.hpp"
#include "remote/settings.hpp"
#include <cstdlib>
#include <algorithm>
#include <filesystem>
#include <fstream>
namespace codex_rc {
namespace {
std::filesystem::path setting_file(const char *name)
{
    std::filesystem::path root;
    if (const char *base = std::getenv("XDG_CONFIG_HOME"); base && *base)
        root = base;
    else if (const char *home = std::getenv("HOME"); home && *home)
        root = std::filesystem::path(home) / ".config";
    else
        return {};
    return existing_or_current(root / "lilygo-ui-codex-rc" / name, root / "lilygo-ui-agent-rc" / name);
}
bool has_ssh_override()
{
    return rc_env("HOST") || rc_env("LOCAL_BRIDGE");
}
void remember(const std::string &host)
{
    if (has_ssh_override()) return;
    auto path = setting_file("host");
    if (path.empty()) return;
    std::error_code ec;
    std::filesystem::create_directories(path.parent_path(), ec);
    if (!ec) std::ofstream(path) << host << '\n';
}
}  // namespace
RemoteVM::RemoteVM()
{
    if (const char *configured = rc_env("HOST"))
        host = configured;
    else {
        std::ifstream file(setting_file("host"));
        std::getline(file, host);
    }
    if (!Link::valid_host(host)) host.clear();
    if (!has_ssh_override() && paired()) reconnect({});
}
void RemoteVM::changed()
{
    revision.set(revision.value() == INT32_MAX ? 0 : revision.value() + 1);
}
void RemoteVM::connect(const std::string &destination)
{
    disconnect();
    host = destination;
    ssh_ = true;
    if (link_.start(host, notice)) {
        mode      = Connecting;
        deadline_ = std::chrono::steady_clock::now() + std::chrono::seconds(40);
    }
    changed();
}
bool RemoteVM::paired() const
{
    const auto setting = setting_file("paired.json");
    std::error_code ec;
    return !setting.empty() && std::filesystem::is_regular_file(setting, ec);
}
void RemoteVM::pair(std::string code, const std::string &address)
{
    code.erase(std::remove(code.begin(), code.end(), ' '), code.end());
    if (!Link::valid_code(code)) {
        notice = "Enter the " + std::to_string(pair_code_length) + "-digit pairing code shown on your computer.";
        changed();
        return;
    }
    open_lan(code, address);
}
void RemoteVM::reconnect(const std::string &address)
{
    open_lan({}, address);
}
void RemoteVM::open_lan(const std::string &code, const std::string &address)
{
    disconnect();
    ssh_ = false;
    if (link_.start_paired(code, address, notice)) {
        mode      = Connecting;
        deadline_ = std::chrono::steady_clock::now() + std::chrono::seconds(45);
    }
    changed();
}
void RemoteVM::disconnect(std::string reason)
{
    link_.close();
    state    = Snapshot{};
    pending_ = 0;
    operation_.clear();
    pending_text_.clear();
    pending_thread_.clear();
    notice = std::move(reason);
    mode   = Offline;
    changed();
}
void RemoteVM::dismiss_notice()
{
    if (notice.empty()) return;
    notice.clear();
    changed();
}
bool RemoteVM::execute(Command command)
{
    if (mode != Online || busy()) return false;
    if (serial_ == INT32_MAX) serial_ = 0;
    int seq = ++serial_;
    if (!link_.send(command.encode(seq))) {
        disconnect("Could not send the request. Reconnect and try again.");
        return false;
    }
    notice.clear();
    pending_        = seq;
    operation_      = command.op;
    pending_text_   = command.text;
    pending_thread_ = command.thread;
    deadline_       = std::chrono::steady_clock::now() + std::chrono::seconds(60);
    changed();
    return true;
}
void RemoteVM::tick()
{
    if (!link_.connected()) return;
    std::string error;
    std::vector<std::string> messages;
    const bool alive = link_.poll(messages, error);
    bool update      = false;
    for (const auto &line : messages) {
        auto event = decode(line);
        if (event.type == Event::Type::Fatal) {
            disconnect(event.message);
            return;
        }
        if (event.type == Event::Type::State) {
            if (mode != Online && ssh_) remember(host);
            mode   = Online;
            state  = std::move(event.state);
            update = true;
        } else if (pending_ && event.sequence == pending_) {
            if (event.type == Event::Type::Error)
                notice = event.message;
            else if (operation_ == "send") {
                sent_text   = pending_text_;
                sent_thread = pending_thread_;
                ++send_ack;
            }
            pending_ = 0;
            operation_.clear();
            update = true;
        }
    }
    if (!alive) {
        disconnect(error);
        return;
    }
    if ((mode == Connecting || busy()) && std::chrono::steady_clock::now() > deadline_) {
        disconnect("Connection timed out. Reconnect to check the task status.");
        return;
    }
    if (update) changed();
}
}  // namespace codex_rc
