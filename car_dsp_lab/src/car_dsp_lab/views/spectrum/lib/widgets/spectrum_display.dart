import 'package:flutter/material.dart';

import '../audio/spectrum_analyzer.dart';
import '../config/vfd_config.dart';
import '../painters/vfd_painter.dart';
import '../painters/dot_text.dart';
import '../controllers/runtime_log.dart';

/// SpectrumDisplay ― 描画部の独立コンポーネント
///
/// CustomPaint(painter: VfdPainter(repaint: analyzer)) により
/// setState / build を経由せず paint() だけが 60fps で呼ばれる。
/// RepaintBoundary で周囲の再描画から切り離す。
class SpectrumDisplay extends StatefulWidget {
  const SpectrumDisplay({
    super.key,
    required this.analyzer,
    required this.topText,
    this.previousTopText,
    this.topTextPhase = 1.0,
    this.dimmed = false,
    this.timeText = '',
    this.noticeText,
    this.scrollAlways = false,
  });

  final SpectrumAnalyzer analyzer;
  final String topText;
  final String? previousTopText;
  final double topTextPhase;
  final bool dimmed;
  final String timeText;
  final String? noticeText;
  final bool scrollAlways;

  @override
  State<SpectrumDisplay> createState() => _SpectrumDisplayState();
}

class _SpectrumDisplayState extends State<SpectrumDisplay> {
  DotText? _dots;
  String? _preparedValue;
  double _scrollStart = 0;
  @override
  void initState() {
    super.initState();
    _prepare();
  }

  @override
  void didUpdateWidget(SpectrumDisplay old) {
    super.didUpdateWidget(old);
    if (old.topText != widget.topText || old.noticeText != widget.noticeText) {
      _prepare();
    }
  }

  void _prepare() {
    final value = widget.noticeText ?? widget.topText;
    if (_preparedValue == value && _dots != null) {
      return;
    }
    _preparedValue = value;
    _scrollStart = widget.analyzer.frame.animTime;
    _dots = DotText.cached(value);
    if (_dots != null) {
      return;
    }
    DotText.prepare(value)
        .then((dots) {
          if (mounted && (widget.noticeText ?? widget.topText) == value) {
            setState(() => _dots = dots);
          }
        })
        .catchError((Object error) {
          RuntimeLog.write('Dot title: $error');
        });
  }

  @override
  Widget build(BuildContext context) {
    return RepaintBoundary(
      child: ClipRRect(
        borderRadius: BorderRadius.circular(VfdConfig.panelCornerRadius),
        child: CustomPaint(
          size: Size.infinite,
          isComplex: true,
          willChange: true,
          painter: VfdPainter(
            frame: widget.analyzer.frame,
            opening: widget.analyzer.opening,
            topText: widget.topText,
            noticeText: widget.noticeText,
            topDots: _dots,
            scrollStart: _scrollStart,
            scrollAlways: widget.scrollAlways,
            previousTopText: widget.previousTopText ?? '',
            topTextPhase: widget.topTextPhase,
            dimmed: widget.dimmed,
            timeText: widget.timeText,
            repaint: widget.analyzer,
          ),
        ),
      ),
    );
  }
}
