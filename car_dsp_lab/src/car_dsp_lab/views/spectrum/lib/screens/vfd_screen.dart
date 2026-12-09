import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../models/music_service.dart';
import '../models/deck_image.dart';

import 'package:flutter/services.dart';

import '../audio/spectrum_analyzer.dart';
import '../controllers/lab_controller.dart';
import '../controllers/header_controller.dart';
import '../controllers/music_controller.dart';
import '../controllers/source_controller.dart';
import '../controllers/runtime_log.dart';
import '../models/media_text.dart';
import '../models/vfd_modes.dart';
import '../widgets/control_panel.dart';
import '../widgets/spectrum_display.dart';
import '../widgets/spectrum_sensitivity.dart';
import '../widgets/music_panel.dart';
import '../widgets/deck_key.dart';
import '../widgets/deck_panel.dart';
import '../widgets/dsp_route_status.dart';
import '../widgets/embedded_display.dart';

class VfdScreen extends StatefulWidget {
  const VfdScreen({
    super.key,
    this.controller,
    this.musicController,
    this.sourceController,
  });
  final LabController? controller;
  final MusicController? musicController;
  final SourceController? sourceController;
  @override
  State<VfdScreen> createState() => _VfdScreenState();
}

class _VfdScreenState extends State<VfdScreen> with TickerProviderStateMixin {
  late final SpectrumAnalyzer _analyzer;
  late final LabController _lab;
  final _header = HeaderController();
  late final MusicController _music;
  late final SourceController _sources;
  bool _dimmed = false;
  bool _closing = false;
  bool _labDisposed = false;
  static const _window = MethodChannel('car_dsp/window');
  String? _shownError;
  String? _shownMusicError;
  Timer? _clock;
  Timer? _displayContext;
  String? _lastImageModel;
  @override
  void initState() {
    super.initState();
    _analyzer = SpectrumAnalyzer(vsync: this);
    _music = widget.musicController ?? MusicController();
    _music.addListener(_musicChanged);
    _sources =
        widget.sourceController ??
        SourceController(
          music: _music,
          persist: widget.controller == null,
          beforeSwitch: _pauseNative,
          radioCommand: (method, params) => _lab.command(method, params),
          nativeSnapshot: Platform.isAndroid ? () => _lab.state : null,
        );
    _sources.addListener(_sourceChanged);
    _header.addListener(_headerChanged);
    _lab = widget.controller ?? LabController();
    _lab.onLevels = _analyzer.updateLevels;
    _lab.addListener(_refresh);
    _refresh();
    if (Platform.isAndroid) {
      unawaited(_lab.connect().then((_) => _sources.load()));
    } else {
      unawaited(_sources.load());
      unawaited(_lab.connect());
    }
    _clock = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted && !_closing && _analyzer.frame.topMode == 'clock') {
        setState(() {});
      }
    });
    if (Platform.isWindows && _lab.startBackend) {
      _displayContext = Timer.periodic(
        const Duration(milliseconds: 500),
        (_) => _sendDisplayContext(),
      );
    }
    _window.setMethodCallHandler((call) async {
      if (call.method == 'closing') await _closeWindow();
    });
  }

  Future<void> _closeWindow() async {
    if (_closing) return;
    _closing = true;
    // Release WebView channels/textures while the native Flutter engine lives.
    Navigator.of(context).popUntil((route) => route.isFirst);
    await WidgetsBinding.instance.endOfFrame;
    await _music.shutdown();
    await _lab.flushSettings();
    _lab.removeListener(_refresh);
    _lab.dispose();
    _labDisposed = true;
    RuntimeLog.write('Window resources closed');
  }

  void _refresh() {
    if (_closing) return;
    _sources.acceptNativeProvider((_lab.state['music'] as Map?)?['provider']);
    _sources.updatePlayback(
      Map<String, dynamic>.from(_lab.state['radio'] as Map? ?? {}),
    );
    _header.update(
      _lab.state['media'] as Map? ?? {},
      _lab.state['display_notice'] as Map? ?? {},
    );
    final display = _lab.state['display'] as Map?;
    if (display != null) {
      _analyzer.response = display['spectrum_response'] as int? ?? 4;
      final model = display['model'] as String? ?? 'dpx770';
      if (model != _lastImageModel) {
        final openingKey = _lastImageModel == null
            ? 'opening_on_start'
            : 'opening_on_switch';
        _analyzer.configureOpening(
          play: model == 'dpx770' && display[openingKey] != false,
        );
        _lastImageModel = model;
        if (model == DeckImage.pygame770) _sendDisplayContext();
      }
      final frame = _analyzer.frame;
      frame.redEnabled = display['red_enabled'] != false;
      frame.brightness = display['brightness'] as int? ?? 13;
      frame.bluePattern = display['blue_pattern'] as int? ?? 2;
      frame.whitePattern = display['white_pattern'] as int? ?? 2;
      frame.topMode = display['top_mode'] as String? ?? 'track';
      _dimmed = display['dimmed'] == true;
      final mode =
          SpeAnaMode.values
              .where((m) => m.name == display['mode'])
              .firstOrNull ??
          SpeAnaMode.peakHold;
      if (frame.speAnaMode != mode) _analyzer.setSpeAnaMode(mode);
    }
    _analyzer.frame.fileSource = (_lab.state['source'] ?? 'pc') != 'pc';
    _analyzer.frame.position = _lab.settings['position'] as String? ?? 'All';
    _analyzer.frame.attenuated = _lab.state['media']?['att'] == true;
    _analyzer.frame.dspEnabled =
        _lab.dspEnabled &&
        (_lab.pcActive || _lab.state['playing'] == true) &&
        !_lab.reference;
    _analyzer.frame.eqMode =
        _lab.settings['eq_mode'] == 'Flat' ||
            (_lab.state['eq_active'] == false &&
                _lab.state['effects_available'] == false)
        ? EqualizerMode.flat
        : EqualizerMode.user;
    _analyzer.refreshDisplay();
    final error =
        _lab.failure ??
        _lab.state['error']?.toString() ??
        _lab.state['embedded_display']?['error']?.toString() ??
        _sources.playbackError;
    if (error != null && error != _shownError) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(error),
            duration: const Duration(seconds: 8),
            action: SnackBarAction(label: '設定', onPressed: () => _panel(3)),
          ),
        );
      });
    }
    _shownError = error;
    if (mounted) setState(() {});
  }

  void _headerChanged() {
    if (mounted) setState(() {});
    if (_lab.state['display']?['model'] == DeckImage.pygame770) {
      _sendDisplayContext();
    }
  }

  String get _radioTitle => _sources.reception == 'antenna'
      ? 'NO TUNER'
      : _sources.station?.name ?? 'SELECT STATION';

  String get _radioStatus => _sources.reception == 'antenna'
      ? ''
      : '${_sources.radioService.label} / ${_sources.playbackLabel}';

  String _sourceLabel(Map<String, dynamic> transport) =>
      _lab.state['source'] != 'pc'
      ? MediaText.source({..._lab.state, 'media': transport})
      : _sources.label;

  void _sendDisplayContext() {
    if (_displayContext == null || !mounted || _closing || !_lab.ready) return;
    final native = _lab.state['media'] as Map? ?? {};
    final preview = _lab.state['display']?['model'] == DeckImage.pygame770;
    unawaited(
      _lab.command('display_context', {
        'source': _sources.isRadio ? 'TUNER' : 'AUX',
        'provider': _sources.provider.name,
        'media': _music.media(native),
        if (preview)
          'receiver': {
            'source_label': _sourceLabel(_sources.media(native)),
            if (_sources.isRadio) 'radio_title': _radioTitle,
            if (_sources.isRadio) 'radio_status': _radioStatus,
            'notice': _header.volumeText,
          },
      }),
    );
  }

  void _musicChanged() {
    if (!mounted || _closing) return;
    setState(() {});
    final error = _music.native ? _music.error : _music.controlError;
    if (error != null && error != _shownMusicError) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error)));
    }
    _shownMusicError = error;
  }

  String? _shownSourceError;
  void _sourceChanged() {
    if (!mounted || _closing) return;
    setState(() {});
    if (_sources.error != null && _sources.error != _shownSourceError) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(_sources.error!)));
    }
    _shownSourceError = _sources.error;
  }

  void _openMusic() {
    if (_sources.isRadio && _sources.reception == 'antenna') {
      _header.show('NO TUNER');
      _panel(3);
      return;
    }
    if (_sources.isRadio) {
      unawaited(_sources.openRadio());
      return;
    }
    if (_music.native && _music.service != MusicService.local) {
      unawaited(_music.launchOfficial());
      return;
    }
    _showMusic();
  }

  void _showMusic() {
    unawaited(
      showDialog<void>(
        context: context,
        builder: (_) => MusicPanel(music: _music, lab: _lab, sources: _sources),
      ),
    );
  }

  Future<void> _pauseNative() async {
    if ((_lab.state['source'] ?? 'pc') != 'pc') {
      await _lab.command('source', {'source': 'pc'});
    }
    // Stop a native external player before moving to another source.
    final current = _music.media(_lab.state['media'] as Map? ?? {});
    if (current['playing'] == true &&
        current['web'] != true &&
        current['can_toggle'] == true) {
      await _lab.command('media', {'action': 'pause'});
    }
  }

  Future<void> _cycleSource() async {
    await _sources.cycle();
    if (!mounted || _closing) return;
    _header.show(_sources.label);
  }

  Future<void> _tune(int direction, {bool automatic = false}) async {
    await _sources.tune(direction, automatic: automatic);
    if (mounted && !_closing) {
      _header.show(_sources.station?.name ?? _sources.label);
    }
  }

  void _panel(int section) => unawaited(
    showDialog<void>(
      context: context,
      builder: (_) => ControlPanel(
        lab: _lab,
        section: section,
        onText: (_) {},
        sources: _sources,
        openMusic: _openMusic,
        musicSettings: _showMusic,
      ),
    ),
  );
  Widget _key(
    String label,
    IconData icon,
    VoidCallback? action, {
    bool selected = false,
    VoidCallback? onLongPress,
    String? hint,
    String? detail,
    bool stacked = false,
    bool repeat = false,
    double height = 44,
  }) => DeckKey(
    label: label,
    icon: icon,
    selected: selected,
    hint: hint,
    detail: detail,
    stacked: stacked,
    height: height,
    onRepeat: repeat ? action : null,
    onLongPress: onLongPress == null
        ? null
        : () {
            _lab.feedback();
            onLongPress();
          },
    onPressed: action == null
        ? null
        : () {
            _lab.feedback();
            action();
          },
  );

  @override
  Widget build(BuildContext context) {
    final enabled =
        _lab.ready && !_lab.waiting && _lab.state['exporting'] != true;
    final native = _lab.state['media'] as Map? ?? {};
    final transport = _sources.media(native);
    final media = MediaText.fromState({..._lab.state, 'media': transport});
    final mediaEnabled = enabled && transport['busy'] != true;
    final effectsEnabled = enabled && _lab.state['effects_available'] != false;
    final eqEnabled =
        enabled &&
        (_lab.state['eq_available'] ?? _lab.state['effects_available']) !=
            false;
    VoidCallback? control(String action, String capability) =>
        _sources.isRadio &&
            (action == 'next' || action == 'previous' || action == 'toggle')
        ? null
        : mediaEnabled && transport[capability] == true
        ? () =>
              transport['web'] == true &&
                  !action.startsWith('volume_') &&
                  action != 'att'
              ? unawaited(_music.control(action))
              : _lab.command('media', {'action': action})
        : null;
    final imageModel = _lab.state['display']?['model'] as String? ?? 'dpx770';
    final topKey = DeckImage.topKey(imageModel);
    final topMode = _lab.state['display']?[topKey] as String? ?? 'track';
    final preset = (_lab.catalog['presets'] as List? ?? [])
        .cast<Map>()
        .where((p) => p['key'] == _lab.settings['preset_key'])
        .firstOrNull;
    final spectrumMode =
        SpeAnaMode.values
            .where((m) => m.name == _lab.state['display']?['mode'])
            .firstOrNull ??
        SpeAnaMode.peakHold;
    _analyzer.frame.sourceLabel = _sourceLabel(transport);
    final clockMode = topMode == 'clock';
    final currentEmbedded = _lab.state['embedded_display'] as Map? ?? {};
    final embeddedState = currentEmbedded['model'] == imageModel
        ? currentEmbedded
        : const <String, dynamic>{};
    final embedded =
        Platform.isWindows &&
        embeddedState['error'] == null &&
        DeckImage.embeddedModels.contains(imageModel);
    final preparingImage =
        Platform.isWindows &&
        _lab.startBackend &&
        !_lab.ready &&
        _lab.state['display'] is! Map;
    final blackBackdrop = embedded || preparingImage;
    _analyzer.frame.inputLabel = Platform.isAndroid
        ? (_sources.isRadio ? _sources.source : 'APP')
        : 'PC';
    _analyzer.frame.panelControls = true;
    return Scaffold(
      backgroundColor: blackBackdrop ? Colors.black : null,
      body: SafeArea(
        child: Center(
          child: SizedBox.expand(
            child: Container(
              margin: EdgeInsets.all(
                MediaQuery.sizeOf(context).height < 480 ? 4 : 12,
              ),
              padding: EdgeInsets.all(
                MediaQuery.sizeOf(context).height < 480 ? 6 : 10,
              ),
              decoration: BoxDecoration(
                color: blackBackdrop ? Colors.black : const Color(0xFF080B15),
                border: Border.all(
                  color: blackBackdrop ? Colors.black : const Color(0xFF2F414F),
                ),
                borderRadius: BorderRadius.circular(16),
              ),
              child: DeckPanel(
                compact: Platform.isAndroid,
                insetDisplay: blackBackdrop,
                display: Column(
                  children: [
                    Expanded(
                      child: preparingImage
                          ? const ColoredBox(
                              color: Colors.black,
                              child: Center(
                                child: Text(
                                  '表示を準備しています…',
                                  style: TextStyle(
                                    color: Color(0xFF7FACAA),
                                    fontSize: 13,
                                  ),
                                ),
                              ),
                            )
                          : embedded
                          ? EmbeddedDisplay(
                              state: embeddedState,
                              onFailure: () => unawaited(
                                _lab.command('display_failed', {
                                  'epoch': embeddedState['epoch'],
                                  'model': imageModel,
                                }),
                              ),
                            )
                          : SpectrumDisplay(
                              analyzer: _analyzer,
                              topText: clockMode
                                  ? MediaText.displayClock(DateTime.now())
                                  : _sources.isRadio
                                  ? _radioTitle
                                  : media.line(
                                      showArtist:
                                          _lab.state['display']?['show_artist'] !=
                                          false,
                                    ),
                              noticeText: _header.volumeText,
                              timeText: clockMode
                                  ? ''
                                  : _sources.isRadio
                                  ? _radioStatus
                                  : media.time,
                              scrollAlways:
                                  !clockMode &&
                                  _lab.state['display']?['scroll_mode'] ==
                                      'always',
                              dimmed: _dimmed,
                            ),
                    ),
                    if (Platform.isAndroid)
                      DspRouteStatus(
                        status: _lab.state['system_dsp'] as Map? ?? {},
                        version: _lab.state['app_version']?.toString(),
                      ),
                  ],
                ),
                radioUp: _key(
                  'ラジオ＋',
                  Icons.radio,
                  enabled && _sources.canTune ? () => _tune(1) : null,
                  onLongPress: enabled && _sources.canTune
                      ? () => _tune(1, automatic: true)
                      : null,
                  hint: '1秒長押し: 局一覧を更新して次の局へ',
                  detail: '長押し Auto',
                ),
                radioDown: _key(
                  'ラジオ−',
                  Icons.radio,
                  enabled && _sources.canTune ? () => _tune(-1) : null,
                ),
                volumeUp: _key(
                  '音量＋',
                  Icons.volume_up,
                  control('volume_up', 'volume_available'),
                  repeat: Platform.isAndroid,
                  height: 82,
                ),
                volumeDown: _key(
                  '音量−',
                  Icons.volume_down,
                  control('volume_down', 'volume_available'),
                  repeat: Platform.isAndroid,
                  height: 82,
                ),
                transport: [
                  _key(
                    _sources.isRadio ? '再接続' : 'Open',
                    Icons.open_in_new,
                    _sources.isRadio
                        ? (enabled && _sources.canReconnect ? _openMusic : null)
                        : (_sources.busy ? null : _openMusic),
                    hint: _sources.isRadio
                        ? '受信エラー時に選択した局へ再接続する'
                        : '選択中の公式プレーヤーを開く',
                    stacked: Platform.isAndroid,
                  ),
                  _key(
                    '前の曲',
                    Icons.skip_previous,
                    control('previous', 'can_previous'),
                    stacked: Platform.isAndroid,
                  ),
                  _key(
                    _sources.isRadio
                        ? '停止'
                        : transport['playing'] == true
                        ? '一時停止'
                        : '再生',
                    _sources.isRadio
                        ? Icons.stop
                        : transport['playing'] == true
                        ? Icons.pause
                        : Icons.play_arrow,
                    control('toggle', 'can_toggle'),
                    stacked: Platform.isAndroid,
                    hint: _sources.isRadio
                        ? 'ラジオは常時ライブ受信。停止はSRCでソースを切替'
                        : transport['available'] == true
                        ? '再生 / 一時停止'
                        : '公式プレーヤーを開いて再生してください',
                  ),
                  _key(
                    '次の曲',
                    Icons.skip_next,
                    control('next', 'can_next'),
                    stacked: Platform.isAndroid,
                  ),
                ],
                controls: [
                  SpectrumSensitivity(
                    lab: _lab,
                    showGain:
                        !Platform.isAndroid &&
                        _lab.state['platform'] != 'android',
                    response:
                        _lab.state['display']?['spectrum_response'] as int? ??
                        4,
                    value:
                        _lab.state['display']?['spectrum_gain_db'] as int? ??
                        12,
                    enabled: enabled,
                  ),
                  _key(
                    '機器 / 設定',
                    Icons.settings,
                    () => _panel(3),
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'EQ',
                    Icons.equalizer,
                    eqEnabled ? () => _lab.action('eq_cycle') : null,
                    selected:
                        eqEnabled &&
                        _lab.settings['eq_mode'] != 'Flat' &&
                        (_lab.state['effects_available'] != false ||
                            _lab.state['eq_active'] == true),
                    detail:
                        eqEnabled &&
                            _lab.state['effects_available'] == false &&
                            _lab.state['music']?['external_eq']?['connected'] !=
                                true
                        ? '接続待ち'
                        : _lab.settings['eq_mode'] as String?,
                    hint: '押すたびにEQを切り替える',
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'DSP',
                    Icons.surround_sound,
                    effectsEnabled ? () => _lab.action('dsp_cycle') : null,
                    onLongPress: effectsEnabled
                        ? () => _lab.action('dsp_off')
                        : null,
                    selected: _lab.dspEnabled,
                    detail: _lab.state['effects_available'] == false
                        ? '外部音声対象外'
                        : _lab.dspEnabled
                        ? (preset?['name'] as String?)
                        : 'DSP OFF',
                    hint: _lab.state['effects_available'] == false
                        ? 'ソースの連携設定から外部DSPを有効にしてください'
                        : '押すと音場を開始 / 切替。1秒長押しでDSP OFF',
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'SPEANA',
                    Icons.graphic_eq,
                    enabled ? () => _lab.action('spectrum_cycle') : null,
                    detail: DeckImage.modeName(
                      _lab.state['display'] as Map? ?? {},
                      spectrumMode.displayName,
                    ),
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'DISP',
                    Icons.display_settings,
                    enabled
                        ? () {
                            final modes = DeckImage.topModes(imageModel);
                            _lab.command('display', {
                              topKey:
                                  modes[(modes.indexOf(topMode) + 1) %
                                      modes.length],
                            });
                          }
                        : null,
                    detail: {
                      'track': '曲情報',
                      'dolphin': 'イルカ',
                      'character': 'キャラクター',
                      'clock': '時計',
                    }[topMode],
                    hint: DeckImage.topModes(imageModel)
                        .map(
                          (mode) => const {
                            'track': '曲情報',
                            'dolphin': 'イルカ',
                            'character': 'キャラクター',
                            'clock': '時計',
                          }[mode],
                        )
                        .join(' → '),
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'ATT',
                    Icons.volume_off,
                    native['att_available'] == false
                        ? null
                        : control('att', 'volume_available'),
                    selected: native['att'] == true,
                    detail: native['att'] == true ? 'ON' : null,
                    hint: '音量を約1/10にする / 元に戻す',
                    stacked: true,
                    height: 64,
                  ),
                  _key(
                    'SRC',
                    Icons.input,
                    _sources.busy ? null : _cycleSource,
                    detail: _sources.label,
                    hint: '${_sources.provider.label} → FM → AM',
                    stacked: true,
                    height: 64,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  void dispose() {
    _window.setMethodCallHandler(null);
    if (!_labDisposed) _lab.removeListener(_refresh);
    _clock?.cancel();
    _displayContext?.cancel();
    _header.dispose();
    _sources.removeListener(_sourceChanged);
    if (widget.sourceController == null) _sources.dispose();
    _music.removeListener(_musicChanged);
    if (widget.musicController == null) _music.dispose();
    _lab.onLevels = null;
    if (widget.controller == null && !_labDisposed) _lab.dispose();
    _analyzer.dispose();
    super.dispose();
  }
}
