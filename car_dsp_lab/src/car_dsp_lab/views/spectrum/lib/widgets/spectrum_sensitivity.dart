import 'dart:async';

import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import 'deck_key.dart';

/// Adjust how high the meters rise and how quickly they follow the audio.
class SpectrumSensitivity extends StatefulWidget {
  const SpectrumSensitivity({
    super.key,
    required this.lab,
    required this.value,
    required this.response,
    required this.showGain,
    required this.enabled,
  });
  final LabController lab;
  final int value;
  final int response;
  final bool showGain;
  final bool enabled;

  @override
  State<SpectrumSensitivity> createState() => _SpectrumSensitivityState();
}

class _SpectrumSensitivityState extends State<SpectrumSensitivity> {
  static const _minimum = -12;
  static const _maximum = 30;
  static const _standard = 12;

  late int _value = widget.value.clamp(_minimum, _maximum);
  late int _response = widget.response.clamp(1, 5);
  final _pending = <String, int>{};
  bool _sending = false;
  bool _dragging = false;

  @override
  void didUpdateWidget(SpectrumSensitivity oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_dragging && !_sending) {
      _value = widget.value.clamp(_minimum, _maximum);
      _response = widget.response.clamp(1, 5);
    }
  }

  void _change({int? gain, int? response}) {
    if (gain != null && gain != _value) _pending['spectrum_gain_db'] = gain;
    if (response != null && response != _response) {
      _pending['spectrum_response'] = response;
    }
    if (_pending.isEmpty) return;
    setState(() {
      _value = gain ?? _value;
      _response = response ?? _response;
    });
    unawaited(_apply());
  }

  /// Send the first step immediately and retain the latest step during the reply.
  Future<void> _apply() async {
    if (_sending) return;
    _sending = true;
    try {
      while (mounted && widget.lab.ready && _pending.isNotEmpty) {
        final patch = Map<String, int>.of(_pending);
        _pending.clear();
        await widget.lab.command('display', patch);
      }
    } finally {
      _sending = false;
    }
  }

  /// Display one vertical control with its value and screen-reader units.
  Widget _slider(
    String key,
    String title,
    String detail,
    int value,
    int low,
    int high,
    double height,
    String Function(double) format,
    ValueChanged<int> change,
  ) {
    return Expanded(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(title),
          const SizedBox(height: 4),
          Text(detail, style: Theme.of(context).textTheme.titleLarge),
          SizedBox(
            width: 48,
            height: height,
            child: RotatedBox(
              quarterTurns: -1,
              child: Semantics(
                label: title,
                child: Slider(
                  key: ValueKey(key),
                  min: low.toDouble(),
                  max: high.toDouble(),
                  divisions: high - low,
                  value: value.toDouble(),
                  semanticFormatterCallback: format,
                  onChangeStart: (_) => _dragging = true,
                  onChanged: widget.enabled ? (n) => change(n.round()) : null,
                  onChangeEnd: (_) {
                    _dragging = false;
                    widget.lab.feedback();
                  },
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final gain = '${_value >= 0 ? '+' : ''}$_value dB';
    final trackHeight = (MediaQuery.sizeOf(context).height * .36).clamp(
      120.0,
      240.0,
    );
    return MenuAnchor(
      alignmentOffset: const Offset(0, 6),
      onClose: () => _dragging = false,
      style: MenuStyle(
        alignment: AlignmentDirectional.bottomStart,
        padding: const WidgetStatePropertyAll(EdgeInsets.zero),
        backgroundColor: const WidgetStatePropertyAll(Color(0xFF141F2C)),
        side: const WidgetStatePropertyAll(
          BorderSide(color: Color(0xFF2F414F)),
        ),
        shape: WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        ),
      ),
      builder: (context, menu, _) => DeckKey(
        key: const ValueKey('spectrum-sensitivity-button'),
        label: '感度',
        icon: Icons.tune,
        detail: widget.showGain ? gain : '速度 $_response',
        hint: widget.showGain ? 'スペアナ感度と追従速度を調整' : '追従速度を調整',
        selected: menu.isOpen,
        stacked: true,
        height: 64,
        onPressed: widget.enabled
            ? () {
                widget.lab.feedback();
                if (menu.isOpen) {
                  menu.close();
                } else {
                  menu.open();
                }
              }
            : null,
      ),
      menuChildren: [
        SizedBox(
          key: const ValueKey('spectrum-sensitivity-popup'),
          width: widget.showGain ? 236 : 144,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 6),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    if (widget.showGain)
                      _slider(
                        'spectrum-sensitivity',
                        'スペアナ感度',
                        gain,
                        _value,
                        _minimum,
                        _maximum,
                        trackHeight,
                        (n) => '${n.round()} dB',
                        (n) => _change(gain: n),
                      ),
                    _slider(
                      'spectrum-response',
                      '追従速度',
                      '$_response / 5',
                      _response,
                      1,
                      5,
                      trackHeight,
                      (n) => '5段階の${n.round()}',
                      (n) => _change(response: n),
                    ),
                  ],
                ),
                TextButton(
                  onPressed: widget.enabled
                      ? () {
                          widget.lab.feedback();
                          _change(
                            gain: widget.showGain ? _standard : null,
                            response: 4,
                          );
                        }
                      : null,
                  child: const Text('標準に戻す'),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
