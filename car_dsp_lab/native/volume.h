// Default render endpoint volume, separate from Apple Music transport.
#pragma once
#include <mmdeviceapi.h>
#include <endpointvolume.h>
#include <cmath>

static winrt::com_ptr<IAudioEndpointVolume> output_volume(std::wstring* id = nullptr,
    std::wstring const& selected = {}) {
    winrt::com_ptr<IMMDeviceEnumerator> enumerator;
    winrt::check_hresult(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr,
        CLSCTX_ALL, __uuidof(IMMDeviceEnumerator), enumerator.put_void()));
    winrt::com_ptr<IMMDevice> endpoint;
    if (selected.empty())
        winrt::check_hresult(enumerator->GetDefaultAudioEndpoint(eRender, eMultimedia, endpoint.put()));
    else winrt::check_hresult(enumerator->GetDevice(selected.c_str(), endpoint.put()));
    if (id) {
        LPWSTR value = nullptr;
        winrt::check_hresult(endpoint->GetId(&value));
        *id = value;
        CoTaskMemFree(value);
    }
    winrt::com_ptr<IAudioEndpointVolume> volume;
    winrt::check_hresult(endpoint->Activate(__uuidof(IAudioEndpointVolume), CLSCTX_ALL,
        nullptr, volume.put_void()));
    return volume;
}

static void restore_volume_db(double restore, std::string const& id, double expected) {
    auto endpoint = output_volume(nullptr, winrt::to_hstring(id).c_str());
    float current = 0;
    winrt::check_hresult(endpoint->GetMasterVolumeLevel(&current));
    if (!std::isfinite(restore) || !std::isfinite(expected))
        throw winrt::hresult_invalid_argument();
    // External volume changes belong to the user and must never be undone.
    if (std::abs(current - expected) <= 0.6)
        winrt::check_hresult(endpoint->SetMasterVolumeLevel(static_cast<float>(restore), nullptr));
}

static void read_volume(winrt::Windows::Data::Json::JsonObject& result) {
    using winrt::Windows::Data::Json::JsonValue;
    result.SetNamedValue(L"volume_available", JsonValue::CreateBooleanValue(false));
    try {
        std::wstring id;
        auto endpoint = output_volume(&id);
        float value = 0; BOOL muted = FALSE;
        winrt::check_hresult(endpoint->GetMasterVolumeLevelScalar(&value));
        winrt::check_hresult(endpoint->GetMute(&muted));
        float db = 0, minimum = 0, maximum = 0, step = 0;
        winrt::check_hresult(endpoint->GetMasterVolumeLevel(&db));
        winrt::check_hresult(endpoint->GetVolumeRange(&minimum, &maximum, &step));
        result.SetNamedValue(L"volume_id", JsonValue::CreateStringValue(id));
        result.SetNamedValue(L"volume_db", JsonValue::CreateNumberValue(db));
        result.SetNamedValue(L"volume_min_db", JsonValue::CreateNumberValue(minimum));
        result.SetNamedValue(L"volume_available", JsonValue::CreateBooleanValue(true));
        result.SetNamedValue(L"volume", JsonValue::CreateNumberValue(value));
        result.SetNamedValue(L"muted", JsonValue::CreateBooleanValue(muted != FALSE));
    } catch (winrt::hresult_error const&) { /* Device disconnection is a valid idle state. */ }
}

static void set_volume_db(double requested, std::string const& expected_id) {
    std::wstring id;
    auto endpoint = output_volume(&id);
    if (winrt::to_string(id) != expected_id)
        throw winrt::hresult_error(E_FAIL, L"The output device changed. Retry ATT.");
    float minimum = 0, maximum = 0, step = 0;
    winrt::check_hresult(endpoint->GetVolumeRange(&minimum, &maximum, &step));
    if (!std::isfinite(requested) || requested < minimum || requested > maximum)
        throw winrt::hresult_invalid_argument(L"Volume is outside the device range.");
    winrt::check_hresult(endpoint->SetMasterVolumeLevel(static_cast<float>(requested), nullptr));
}

static void change_volume(std::string const& action, double requested = 0) {
    auto endpoint = output_volume();
    float value = 0;
    winrt::check_hresult(endpoint->GetMasterVolumeLevelScalar(&value));
    if (action == "volume_set") {
        if (!std::isfinite(requested) || requested < 0 || requested > 1)
            throw winrt::hresult_invalid_argument(L"Volume must be between 0 and 1.");
        value = static_cast<float>(requested);
    } else {
        value = std::clamp(value + (action == "volume_up" ? 0.05f : -0.05f), 0.0f, 1.0f);
    }
    winrt::check_hresult(endpoint->SetMasterVolumeLevelScalar(value, nullptr));
    if (action == "volume_up") winrt::check_hresult(endpoint->SetMute(FALSE, nullptr));
}
