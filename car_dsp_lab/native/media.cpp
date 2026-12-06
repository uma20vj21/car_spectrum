// Windows music-player transport and metadata. No account or network access.
#define NOMINMAX
#include <windows.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Media.Control.h>
#include <winrt/Windows.Data.Json.h>
#include <algorithm>
#include <chrono>
#include <cctype>
#include <iostream>
#include <thread>
#include "volume.h"

using namespace winrt;
using namespace Windows::Media::Control;
using namespace Windows::Data::Json;

static bool supported_player(GlobalSystemMediaTransportControlsSession const& session) {
    if (!session) return false;
    auto id = to_string(session.SourceAppUserModelId());
    std::transform(id.begin(), id.end(), id.begin(), [](unsigned char c) {return char(std::tolower(c));});
    return id.find("applemusic") != std::string::npos || id.find("spotify") != std::string::npos ||
        id.find("car_dsp_lab") != std::string::npos || id.find("msedge") != std::string::npos ||
        id.find("chrome") != std::string::npos || id.find("firefox") != std::string::npos;
}

static GlobalSystemMediaTransportControlsSession music_session(
    GlobalSystemMediaTransportControlsSessionManager const& manager, std::string const& target = "") {
    GlobalSystemMediaTransportControlsSession fallback{nullptr};
    auto current = manager.GetCurrentSession();
    if (supported_player(current) && (target.empty() || to_string(current.SourceAppUserModelId()) == target)) {
        if (current.GetPlaybackInfo().PlaybackStatus() ==
            GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing) return current;
        fallback = current;
    }
    for (auto const& session : manager.GetSessions()) {
        if (!supported_player(session) || (!target.empty() && to_string(session.SourceAppUserModelId()) != target)) continue;
        if (session.GetPlaybackInfo().PlaybackStatus() ==
            GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing) return session;
        if (!fallback) fallback = session;
    }
    return fallback;
}

static JsonObject read_media(GlobalSystemMediaTransportControlsSessionManager const& manager,
    std::string const& preferred = "") {
    JsonObject result;
    result.SetNamedValue(L"available", JsonValue::CreateBooleanValue(false));
    auto selected = music_session(manager);
    if (!preferred.empty()) {
        GlobalSystemMediaTransportControlsSession match{nullptr};
        for (auto const& candidate : manager.GetSessions()) {
            auto id = to_string(candidate.SourceAppUserModelId());
            std::transform(id.begin(), id.end(), id.begin(), [](unsigned char c) {return char(std::tolower(c));});
            if (!supported_player(candidate) || id.find(preferred) == std::string::npos) continue;
            if (!match) match = candidate;
            if (candidate.GetPlaybackInfo().PlaybackStatus() ==
                GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing) {match = candidate; break;}
        }
        if (match) selected = match;
    }
    if (!selected) return result;
    auto request = selected.TryGetMediaPropertiesAsync();
    if (request.wait_for(std::chrono::seconds(2)) != Windows::Foundation::AsyncStatus::Completed) {
        request.Cancel();
        throw hresult_error(HRESULT_FROM_WIN32(ERROR_TIMEOUT));
    }
    auto media = request.get();
    auto playback = selected.GetPlaybackInfo();
    auto timeline = selected.GetTimelineProperties();
    bool playing = playback.PlaybackStatus() == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing;
    auto controls = playback.Controls();
    result.SetNamedValue(L"can_toggle", JsonValue::CreateBooleanValue(
        controls.IsPlayPauseToggleEnabled() || (playing ? controls.IsPauseEnabled() : controls.IsPlayEnabled())));
    result.SetNamedValue(L"can_next", JsonValue::CreateBooleanValue(controls.IsNextEnabled()));
    result.SetNamedValue(L"can_previous", JsonValue::CreateBooleanValue(controls.IsPreviousEnabled()));
    result.SetNamedValue(L"can_seek", JsonValue::CreateBooleanValue(controls.IsPlaybackPositionEnabled()));
    double start = timeline.StartTime().count() / 1e7;
    double end = timeline.EndTime().count() / 1e7;
    double position = timeline.Position().count() / 1e7 - start;
    double age = std::chrono::duration<double>(winrt::clock::now() - timeline.LastUpdatedTime()).count();
    double rate = playback.PlaybackRate() ? playback.PlaybackRate().Value() : 1.0;
    if (!std::isfinite(rate) || rate < 0 || rate > 8) rate = 1.0;
    if (playing && end > start && age >= 0 && age < 86400) position += age * rate;
    position = std::clamp(position, 0.0, std::max(0.0, end - start));
    result.SetNamedValue(L"available", JsonValue::CreateBooleanValue(!media.Title().empty()));
    result.SetNamedValue(L"title", JsonValue::CreateStringValue(media.Title()));
    result.SetNamedValue(L"artist", JsonValue::CreateStringValue(media.Artist()));
    result.SetNamedValue(L"album", JsonValue::CreateStringValue(media.AlbumTitle()));
    result.SetNamedValue(L"app_id", JsonValue::CreateStringValue(selected.SourceAppUserModelId()));
    result.SetNamedValue(L"playing", JsonValue::CreateBooleanValue(playing));
    result.SetNamedValue(L"playback_rate", JsonValue::CreateNumberValue(rate));
    result.SetNamedValue(L"timeline_available", JsonValue::CreateBooleanValue(end > start));
    result.SetNamedValue(L"position", JsonValue::CreateNumberValue(position));
    result.SetNamedValue(L"duration", JsonValue::CreateNumberValue(std::max(0.0, end - start)));
    return result;
}

static bool transport(GlobalSystemMediaTransportControlsSession const& session,
    std::string const& action, double requested = -1) {
    if (!session) throw hresult_error(E_FAIL, L"The music player is not ready. Play a track in The music player first.");
    auto info = session.GetPlaybackInfo();
    auto controls = info.Controls();
    Windows::Foundation::IAsyncOperation<bool> operation{nullptr};
    if (action == "toggle") {
        if (controls.IsPlayPauseToggleEnabled()) operation = session.TryTogglePlayPauseAsync();
        else if (info.PlaybackStatus() == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing
            && controls.IsPauseEnabled()) operation = session.TryPauseAsync();
        else if (controls.IsPlayEnabled()) operation = session.TryPlayAsync();
    } else if (action == "next" && controls.IsNextEnabled()) operation = session.TrySkipNextAsync();
    else if (action == "previous" && controls.IsPreviousEnabled()) operation = session.TrySkipPreviousAsync();
    // Explicit play/pause/seek are useful for reproducible verification and restoration.
    else if (action == "play" && controls.IsPlayEnabled()) operation = session.TryPlayAsync();
    else if (action == "pause" && controls.IsPauseEnabled()) operation = session.TryPauseAsync();
    else if (action == "seek" && controls.IsPlaybackPositionEnabled()) {
        auto timeline = session.GetTimelineProperties();
        auto start = timeline.StartTime();
        double duration = (timeline.EndTime() - start).count() / 1e7;
        if (!std::isfinite(requested) || requested < 0 || requested > duration)
            throw hresult_invalid_argument(L"Position is outside the track.");
        operation = session.TryChangePlaybackPositionAsync(start.count() + static_cast<int64_t>(requested * 1e7));
    }
    if (!operation) throw hresult_error(E_FAIL, L"The music player does not currently support this control.");
    if (operation.wait_for(std::chrono::seconds(3)) != Windows::Foundation::AsyncStatus::Completed) {
        operation.Cancel(); throw hresult_error(HRESULT_FROM_WIN32(ERROR_TIMEOUT));
    }
    return operation.get();
}

int main(int argc, char** argv) {
    init_apartment(apartment_type::multi_threaded);
    if (argc == 2 && std::string(argv[1]) == "--volume") {
        JsonObject result;
        read_volume(result);
        std::cout << to_string(result.Stringify()) << std::endl;
        return 0;
    }
    if (argc >= 3 && std::string(argv[1]) == "--command") {
        JsonObject result;
        bool ok = false;
        try {
            std::string action = argv[2];
            if (action == "volume_up" || action == "volume_down" || action == "volume_set") {
                change_volume(action, argc >= 4 ? std::stod(argv[3]) : -1); ok = true;
            } else if (action == "volume_db_set" && argc >= 5) {
                set_volume_db(std::stod(argv[3]), argv[4]); ok = true;
            } else if (action == "volume_restore" && argc >= 6) {
                restore_volume_db(std::stod(argv[3]), argv[4], std::stod(argv[5])); ok = true;
            } else if (action == "mute_set" && argc >= 4) {
                if (std::string(argv[3]) != "0" && std::string(argv[3]) != "1")
                    throw hresult_invalid_argument(L"Mute must be 0 or 1.");
                check_hresult(output_volume()->SetMute(std::string(argv[3]) == "1", nullptr)); ok = true;
            } else {
                auto manager = GlobalSystemMediaTransportControlsSessionManager::RequestAsync().get();
                bool targeted = argc >= 5 && std::string(argv[3]) == "--target";
                ok = transport(music_session(manager, targeted ? argv[4] : ""), action,
                    !targeted && argc >= 4 ? std::stod(argv[3]) : -1);
            }
            if (!ok) result.SetNamedValue(L"error", JsonValue::CreateStringValue(L"The music player rejected the command."));
        } catch (hresult_error const& error) {
            result.SetNamedValue(L"error", JsonValue::CreateStringValue(error.message()));
        } catch (std::exception const&) {
            result.SetNamedValue(L"error", JsonValue::CreateStringValue(L"Invalid command argument."));
        }
        result.SetNamedValue(L"ok", JsonValue::CreateBooleanValue(ok));
        read_volume(result);
        std::cout << to_string(result.Stringify()) << std::endl;
        return ok ? 0 : 1;
    }
    std::string preferred;
    bool once = false;
    for (int i = 1; i < argc; ++i) {
        if (std::string(argv[i]) == "--once") once = true;
        if (std::string(argv[i]) == "--prefer" && i + 1 < argc) preferred = argv[++i];
    }
    GlobalSystemMediaTransportControlsSessionManager manager{nullptr};
    do {
        try {
            if (!manager) manager = GlobalSystemMediaTransportControlsSessionManager::RequestAsync().get();
            auto result = read_media(manager, preferred);
            // Read after asynchronous SMTC so old endpoint volume cannot undo ATT state.
            read_volume(result);
            std::cout << to_string(result.Stringify()) << std::endl;
        } catch (hresult_error const& error) {
            manager = nullptr;
            JsonObject result;
            result.SetNamedValue(L"available", JsonValue::CreateBooleanValue(false));
            result.SetNamedValue(L"error", JsonValue::CreateStringValue(error.message()));
            read_volume(result);
            std::cout << to_string(result.Stringify()) << std::endl;
        }
        if (once) break; // reproducible, read-only diagnostics
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
    } while (std::cout.good());
    return 0;
}
