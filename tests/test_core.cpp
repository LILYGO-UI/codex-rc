#include "remote/model.hpp"
#include "remote/link.hpp"
#include <cassert>
using namespace codex_rc;
int main()
{
    assert(Link::valid_host("dev@my-mac.local"));
    assert(!Link::valid_host("-oProxyCommand=x"));
    assert(!Link::valid_host("host; echo x"));
    assert(Link::valid_code("0042"));
    assert(!Link::valid_code("042"));
    assert(!Link::valid_code("12345678"));
    assert(!Link::valid_code("12a4"));
    auto state = decode(
        R"({"type":"state","project":"p1","thread":"existing","turn":"active","writable":true,"approvals":[{"token":"t","allow":false,"deny":true}]})");
    assert(state.state.thread == "existing" && state.state.approvals.size() == 1 &&
           !state.state.approvals.front().allow);
    // Legacy display fields may contain the same words as user-authored titles or messages.
    const auto legacy = decode(R"({"type":"state","status":"等待输入","title":"等待输入",
        "tasks":[{"title":"本轮权限","status":"等待审批"}],"messages":[{"role":"你","text":"执行命令"}],
        "approvals":[{"title":"本轮权限","detail":"运行中"}]})").state;
    assert(legacy.status == "Awaiting input" && legacy.title == "等待输入");
    assert(legacy.tasks.at(0).status == "Awaiting approval" && legacy.tasks.at(0).name == "本轮权限");
    assert(legacy.messages.at(0).role == "You" && legacy.messages.at(0).text == "执行命令");
    assert(legacy.approvals.at(0).title == "Turn permissions" && legacy.approvals.at(0).detail == "运行中");
    assert(decode("broken").type == Event::Type::Fatal);
    Command send("send");
    send.thread = "existing";
    send.turn   = "active";
    send.text   = "line 1\n\"hi\"";
    assert(send.encode(12).find("line 1\\n\\\"hi\\\"") != std::string::npos);
    assert(Command("project").encode(2).find("\"project\":null") != std::string::npos);
}
