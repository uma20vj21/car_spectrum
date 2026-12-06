#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

// Direct port of DspKernel.kt and LoudnessMeter.kt. No platform reverb substitute.
namespace cardsp {
constexpr double pi = 3.14159265358979323846;
constexpr uint32_t config_key = 0x43445350, stats_key = 0x43445351, source_key = 0x43445352;
struct Config {
    uint32_t version = 1, enabled = 0, att = 0, position = 0;
    uint32_t dbb = 2, compression = 0, tap_count = 0, reserved = 0;
    double gains[9]{};
    double early = 0, late = 0, decay = 0, pre = 0, echo = 0, feedback = 0;
    double echo_ms = 0, cutoff = 6500, room = 1, bass_db = 0, treble_db = 0, rear = 1;
    double taps[16]{};
    bool valid() const {
        if (version != 1 || enabled > 1 || att > 1 || position > 4 || dbb < 1 || dbb > 3 || compression > 3 || tap_count > 16) return false;
        for (double v : gains) if (!std::isfinite(v) || std::abs(v) > 18) return false;
        const double values[] = {early, late, decay, pre, echo, feedback, echo_ms, cutoff, room, bass_db, treble_db, rear};
        for (double v : values) if (!std::isfinite(v)) return false;
        if (early < 0 || early > 20 || late < 0 || late > 20 || decay < 0 || decay > 30 || pre < 0 || pre > 5000 || echo < 0 || echo > 20 || feedback < 0 || feedback > 1 || echo_ms < 0 || echo_ms > 5000 || cutoff < 20 || cutoff > 24000 || room < .1 || room > 5 || std::abs(bass_db) > 18 || std::abs(treble_db) > 18 || rear < 0 || rear > 3) return false;
        for (uint32_t i = 0; i < tap_count; ++i) if (!std::isfinite(taps[i]) || taps[i] < 0 || taps[i] > 5000) return false;
        return true;
    }
};
static_assert(sizeof(Config) == 328, "Versioned configuration ABI");

class Biquad {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0, z1 = 0, z2 = 0;
public:
    void peak(int rate, double frequency, double db) {
        const double a = std::pow(10., db / 40), w = 2 * pi * std::min(frequency, rate * .45) / rate;
        const double alpha = std::sin(w) / 2.5, d = 1 + alpha / a;
        b0 = (1 + alpha * a) / d; b1 = -2 * std::cos(w) / d; b2 = (1 - alpha * a) / d;
        a1 = b1; a2 = (1 - alpha / a) / d;
    }
    void lowpass(int rate, double frequency) {
        const double w = 2 * pi * std::min(frequency, rate * .45) / rate, alpha = std::sin(w) / std::sqrt(2.);
        const double d = 1 + alpha;
        b0 = (1 - std::cos(w)) / (2 * d); b1 = 2 * b0; b2 = b0;
        a1 = -2 * std::cos(w) / d; a2 = (1 - alpha) / d;
    }
    double process(double x) {
        const double y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2; z2 = b2 * x - a2 * y;
        return y;
    }
};
class Loudness {
    struct Filter {
        std::array<double, 3> b{}, a{};
        double z1 = 0, z2 = 0;
        Filter(std::array<double, 3> num, std::array<double, 3> den, int rate) {
            auto retarget = [rate](std::array<double, 3> v) {
                const double r = rate / 48000., n0 = v[0] + v[1] + v[2], n1 = 2 * (v[0] - v[2]) * r;
                const double n2 = (v[0] - v[1] + v[2]) * r * r;
                return std::array<double, 3>{n0 + n1 + n2, 2 * (n0 - n2), n0 - n1 + n2};
            };
            a = retarget(den); b = retarget(num);
            const double divisor = a[0];
            for (int i = 0; i < 3; ++i) { a[i] /= divisor; b[i] /= divisor; }
        }
        double process(double x) {
            const double y = b[0] * x + z1;
            z1 = b[1] * x - a[1] * y + z2; z2 = b[2] * x - a[2] * y;
            return y;
        }
        void reset() { z1=0; z2=0; }
    };
    static Filter shelf(int rate) { return Filter({1.53512485958697, -2.69169618940638, 1.19839281085285}, {1, -1.69065929318241, .73248077421585}, rate); }
    static Filter high(int rate) { return Filter({1, -2, 1}, {1, -1.99004745483398, .99007225036621}, rate); }
    int rate_, hop, index = 0, count = 0;
    std::array<Filter, 2> shelves, highs;
    std::array<double, 30> window{};
    double energy = 0, desired = 0;
    uint64_t audible_frames = 0;
    bool settling = true;
    const double absolute_gate = std::pow(10., (-50 + .691) / 10);
public:
    double lufs = std::numeric_limits<double>::quiet_NaN(), gain_db = 0;
    void reset() {
        for (auto& f : shelves) f.reset(); for (auto& f : highs) f.reset();
        window.fill(0); index=0; count=0; energy=0; desired=0;
        lufs=std::numeric_limits<double>::quiet_NaN(); gain_db=0; audible_frames=0; settling=true;
    }
    explicit Loudness(int rate) : rate_(rate), hop(std::max(1, rate / 10)), shelves{shelf(rate), shelf(rate)}, highs{high(rate), high(rate)} {}
    double process(double left, double right) {
        const double l = highs[0].process(shelves[0].process(left)), r = highs[1].process(shelves[1].process(right));
        energy += l * l + r * r;
        if (++count == hop) {
            const double power = energy / hop;
            window[index] = power > absolute_gate ? power : 0;
            index = (index + 1) % window.size(); count = 0; energy = 0;
            double sum = 0; int audible = 0;
            for (double e : window) if (e > 0) { sum += e; ++audible; }
            if (audible > 0) {
                const double gate = sum / audible * .1;
                sum = 0; audible = 0;
                for (double e : window) if (e >= gate) { sum += e; ++audible; }
                lufs = -.691 + 10 * std::log10(sum / audible);
                desired = power > absolute_gate ? std::clamp(-18 - lufs, -24., 24.) : gain_db;
                if (power > absolute_gate) audible_frames += hop;
                if (audible_frames >= uint64_t(rate_)*2 && (std::abs(desired-gain_db)<.5 || audible_frames>=uint64_t(rate_)*8)) settling = false;
            }
        }
        const double difference = desired - gain_db;
        if (settling || std::abs(difference) > .5)
            gain_db += std::clamp(difference, (settling ? -12. : -1.5) / rate_, (settling ? 3. : .5) / rate_);
        return std::pow(10., gain_db / 20);
    }
};

class Kernel {
    int rate, length, cursor = 0, pre = 1, seat_offset = 1, lookahead;
    Config cfg{};
    std::array<std::array<Biquad, 9>, 2> filters{};
    std::array<Biquad, 2> bass{}, treble{};
    std::array<std::vector<double>, 2> dry, tank, output;
    std::array<int, 48> offsets{};
    std::array<double, 48> tap_gains{};
    size_t tap_size = 0;
    std::array<int, 4> delays{};
    std::array<double, 4> decay_feedback{};
    std::array<int, 6> echo_offsets{};
    std::array<double, 6> echo_gains{};
    std::vector<double> peak_values;
    std::vector<uint64_t> peak_times;
    size_t peak_head = 0, peak_tail = 0;
    double bass_amount = 0, treble_amount = 0, low = 0, tail_l = 0, tail_r = 0;
    double wet_gain = 0, att_gain = 1, envelope = 0, comp_gain = 1, damping = 1, bass_pole = 0, comp_slope = 0, limiter = 1;
    double envelope_release, gain_rise, wet_rise, att_rise, limiter_rise;
    double read(const std::vector<double>& v, int offset) const { return v[(cursor - offset + length) % length]; }
public:
    Loudness loudness;
    double left = 0, right = 0, peak = 0;
    uint64_t frames = 0;
    double limiter_gain_db() const { return 20*std::log10(std::max(limiter,1e-12)); }
    explicit Kernel(int sample_rate) : rate(sample_rate), length(rate * 6), lookahead(std::max(1, int(rate * .005))),
        peak_values(lookahead + 2), peak_times(lookahead + 2),
        envelope_release(std::exp(-1. / (rate * .15))), gain_rise(1 - std::exp(-1. / (rate * .05))),
        wet_rise(1 - std::exp(-1. / (rate * .04))), att_rise(1 - std::exp(-1. / (rate * .015))),
        limiter_rise(1 - envelope_release), loudness(rate) {
        for (int c = 0; c < 2; ++c) {
            dry[c].resize(length); tank[c].resize(length); output[c].resize(lookahead + 1);
            bass[c].lowpass(rate, 190); treble[c].lowpass(rate, 3600);
        }
        configure(cfg);
    }
    void configure(const Config& value) {
        cfg = value;
        bass_amount = std::pow(10., cfg.bass_db / 20) - 1; treble_amount = std::pow(10., cfg.treble_db / 20) - 1;
        const double bands[] = {60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000};
        for (int c = 0; c < 2; ++c) for (int b = 0; b < 9; ++b) filters[c][b].peak(rate, bands[b], cfg.gains[b]);
        tap_size = 0;
        for (int repeat = 0; repeat < 3; ++repeat) for (uint32_t t = 0; t < cfg.tap_count; ++t) {
            offsets[tap_size] = std::min(length - 1, std::max(1, int(cfg.taps[t] * cfg.room * (1 + .032 * repeat) * rate / 1000)));
            ++tap_size; // Kotlin evaluates list.size before adding the Pair.
            tap_gains[tap_size - 1] = .20 * std::pow(.83, double(tap_size - 1));
        }
        for (int i = 0; i < 4; ++i) {
            delays[i] = std::max(1, int((.0297 + .0113 * i) * cfg.room * rate));
            decay_feedback[i] = cfg.decay > 0 ? std::exp(-6.9078 * delays[i] / (rate * cfg.decay)) : 0;
        }
        damping = 1 - std::exp(-2 * pi * std::min(cfg.cutoff, rate * .4) / rate);
        const double cutoffs[] = {70, 140, 280};
        bass_pole = 1 - std::exp(-2 * pi * cutoffs[std::clamp(int(cfg.dbb), 1, 3) - 1] / rate);
        pre = std::min(length - 1, std::max(1, int(cfg.pre * rate / 1000)));
        for (int i = 0; i < 6; ++i) {
            echo_offsets[i] = std::min(length - 1, std::max(1, int(cfg.echo_ms * cfg.room * (i + 1) * rate / 1000)));
            echo_gains[i] = cfg.echo * std::pow(cfg.feedback, i);
        }
        seat_offset = std::max(1, int(.00065 * cfg.room * rate));
        const double slopes[] = {0, .25, .45, .65}; comp_slope = slopes[std::clamp(int(cfg.compression), 0, 3)];
    }
    void process(double in_l, double in_r) {
        const double normalization = loudness.process(in_l, in_r);
        double l = in_l * normalization, r = in_r * normalization;
        const double bl = bass[0].process(l), br = bass[1].process(r), hl = treble[0].process(l), hr = treble[1].process(r);
        l += bl * bass_amount + (l - hl) * treble_amount; r += br * bass_amount + (r - hr) * treble_amount;
        for (int b = 0; b < 9; ++b) { l = filters[0][b].process(l); r = filters[1][b].process(r); }
        dry[0][cursor] = l; dry[1][cursor] = r;
        double wl = 0, wr = 0;
        for (size_t i = 0; i < tap_size; ++i) {
            const double pan = i % 2 == 0 ? .72 : -.72, sum = (read(dry[0], offsets[i]) + read(dry[1], offsets[i])) * .5;
            wl += sum * tap_gains[i] * (1 - pan) * cfg.early; wr += sum * tap_gains[i] * (1 + pan) * cfg.early;
        }
        double tl = 0, tr = 0;
        for (int i = 0; i < 4; ++i) {
            tl += read(tank[0], delays[i]) * decay_feedback[i] * .25;
            tr += read(tank[1], delays[i] + std::min(13, delays[i] / 2)) * decay_feedback[i] * .25;
        }
        tail_l += damping * (tl - tail_l); tail_r += damping * (tr - tail_r);
        tank[0][cursor] = read(dry[0], pre) * .12 + tail_r * .96; tank[1][cursor] = read(dry[1], pre) * .12 + tail_l * .96;
        wl += tail_l * cfg.late; wr += tail_r * cfg.late;
        if (cfg.echo_ms > 0) for (int i = 1; i <= 6; ++i) {
            wl += read(dry[i % 2], echo_offsets[i - 1]) * echo_gains[i - 1];
            wr += read(dry[(i + 1) % 2], echo_offsets[i - 1]) * echo_gains[i - 1];
        }
        wl *= cfg.rear; wr *= cfg.rear;
        const bool active = cfg.enabled && (cfg.early != 0 || cfg.late != 0);
        wet_gain += ((active ? 1. : 0.) - wet_gain) * wet_rise; wet_gain = std::clamp(wet_gain, 0., 1.);
        low += bass_pole * ((l + r) * .5 - low);
        l += wet_gain * (wl + .2 * low); r += wet_gain * (wr + .2 * low);
        if (cfg.enabled) {
            if (cfg.position == 1) r = read(dry[1], seat_offset) + wet_gain * wr;
            else if (cfg.position == 2) l = read(dry[0], seat_offset) + wet_gain * wl;
            else if (cfg.position >= 3) {
                const int offset = std::max(1, int((cfg.position == 3 ? .0002 : .0008) * cfg.room * rate));
                l = read(dry[0], offset) + wet_gain * (wl + .2 * low); r = read(dry[1], offset) + wet_gain * (wr + .2 * low);
            }
            const int step = std::clamp(int(cfg.compression), 0, 3);
            envelope = std::max(std::max(std::abs(l), std::abs(r)), envelope * envelope_release);
            const double db = 20 * std::log10(std::max(envelope, 1e-12));
            const double lift = std::min(3. * step, std::max(0., (-18 - db) * comp_slope)) * std::clamp((db + 80) / 20, 0., 1.);
            const double target = std::pow(10., lift / 20);
            comp_gain = std::min(target, comp_gain + gain_rise * (target - comp_gain));
            l *= comp_gain; r *= comp_gain;
        }
        const double amplitude = std::max(std::abs(l), std::abs(r));
        while (peak_head != peak_tail && frames > uint64_t(lookahead) && peak_times[peak_head] < frames - lookahead) peak_head = (peak_head + 1) % peak_values.size();
        while (peak_head != peak_tail && peak_values[(peak_tail - 1 + peak_values.size()) % peak_values.size()] <= amplitude) peak_tail = (peak_tail - 1 + peak_values.size()) % peak_values.size();
        peak_values[peak_tail] = amplitude; peak_times[peak_tail] = frames; peak_tail = (peak_tail + 1) % peak_values.size();
        const double target = std::min(1., .90 / std::max(peak_values[peak_head], 1e-12));
        limiter = std::min(target, limiter + limiter_rise * (target - limiter));
        const size_t slot = frames % output[0].size(); output[0][slot] = l; output[1][slot] = r;
        att_gain += ((cfg.att ? .1 : 1.) - att_gain) * att_rise;
        left = output[0][(slot + 1) % output[0].size()] * limiter * att_gain;
        right = output[1][(slot + 1) % output[1].size()] * limiter * att_gain;
        peak = std::max(peak, std::max(std::abs(left), std::abs(right)));
        ++frames; cursor = (cursor + 1) % length;
    }
};

class Spectrum {
    int rate, position = 0;
    std::array<std::array<double, 1024>, 2> samples{};
    std::array<double, 1024> window{};
    std::array<double, 9> coefficients{};
    const std::array<double, 9> frequencies{60,120,250,500,1000,2000,4000,8000,16000};
public:
    std::array<double, 18> levels{};
    explicit Spectrum(int sample_rate) : rate(sample_rate) {
        for (int i = 0; i < 1024; ++i) window[i] = .5 - .5 * std::cos(2 * pi * i / 1024);
        for (int i = 0; i < 9; ++i) coefficients[i] = 2 * std::cos(2 * pi * frequencies[i] / rate);
    }
    void add(double l, double r) {
        samples[0][position] = l; samples[1][position] = r;
        if (++position != 1024) return;
        position = 0;
        for (int b = 0; b < 9; ++b) {
            if (frequencies[b] >= rate * .5) { levels[b * 2] = levels[b * 2 + 1] = 0; continue; }
            double power = 0;
            for (int c = 0; c < 2; ++c) {
                double s1 = 0, s2 = 0;
                for (int i = 0; i < 1024; ++i) { const double value = samples[c][i] * window[i] + coefficients[b] * s1 - s2; s2 = s1; s1 = value; }
                power += std::max(0., s1 * s1 + s2 * s2 - coefficients[b] * s1 * s2) * .5;
            }
            const double amplitude = std::sqrt(power) * 4 / 1024;
            levels[b * 2] = levels[b * 2 + 1] = std::clamp((20 * std::log10(std::max(amplitude, 1e-6)) + 60) / 60, 0., 1.);
        }
    }
};
} // namespace cardsp
