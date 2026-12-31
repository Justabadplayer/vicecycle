// Optional, read-only community SDK adapter. Does not touch title memory itself.
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <cmath>
#include <cstdint>
#include "victory_mod_sdk.h"

namespace {
const victory_game_api* game = nullptr;
SOCKET sender = INVALID_SOCKET;
bool winsock = false;
ULONGLONG last_send = 0;
sockaddr_in destination{};

#pragma pack(push, 1)
struct Packet {
    char magic[4];
    std::uint32_t version;
    std::uint32_t pid;
    std::uint64_t tick_ms;
    float x, y, z;
};
#pragma pack(pop)
static_assert(sizeof(Packet) == 32);

void VICTORY_MOD_CALL on_load(const victory_mod_host_api* host) {
    game = victory_mod_game(host);
    if (!VICTORY_GAME_API_HAS(game, player_position) || !game->available || !game->player_position) {
        game = nullptr;
        return;
    }
    WSADATA data{};
    if (WSAStartup(MAKEWORD(2, 2), &data) != 0) return;
    winsock = true;
    sender = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sender == INVALID_SOCKET) return;
    u_long nonblocking = 1;
    if (ioctlsocket(sender, FIONBIO, &nonblocking) != 0) {
        closesocket(sender); sender = INVALID_SOCKET; return;
    }
    destination.sin_family = AF_INET;
    destination.sin_port = htons(47616);
    destination.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    last_send = 0;
}
void VICTORY_MOD_CALL on_frame(const victory_mod_frame*) {
    if (sender == INVALID_SOCKET || !game) return;
    const auto now = GetTickCount64();
    if (now - last_send < 500) return;
    last_send = now;
    if (!game->available(VICTORY_GAME_FEATURE_PLAYER)) return;
    victory_vec3 p{};
    if (game->player_position(&p) != VICTORY_GAME_OK) return;
    if (!std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z)) return;
    Packet packet{{'V','C','P','1'}, 1, GetCurrentProcessId(), now, p.x, p.y, p.z};
    // Non-blocking loopback only. No commands, game writes, or network service.
    sendto(sender, reinterpret_cast<const char*>(&packet), sizeof(packet), 0,
           reinterpret_cast<const sockaddr*>(&destination), sizeof(destination));
}
void VICTORY_MOD_CALL on_unload() {
    if (sender != INVALID_SOCKET) closesocket(sender);
    sender = INVALID_SOCKET;
    if (winsock) WSACleanup();
    winsock = false;
    game = nullptr;
}
const victory_mod_descriptor descriptor{
    sizeof(victory_mod_descriptor), VICTORY_MOD_SDK_ABI_VERSION,
    "ViceCycle Position Telemetry", "0.1.0", on_load, on_frame, on_unload
};
}
VICTORY_MOD_EXPORT const victory_mod_descriptor* VICTORY_MOD_CALL victory_mod_query() {
    return &descriptor;
}
