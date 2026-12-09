import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../controllers/embedded_frames.dart';
import '../models/deck_image.dart';

/// Device artwork only; the containing deck continues to own every button.
class EmbeddedDisplay extends StatefulWidget {
  const EmbeddedDisplay({super.key, required this.state, this.onFailure});
  final Map state;
  final VoidCallback? onFailure;

  @override
  State<EmbeddedDisplay> createState() => _EmbeddedDisplayState();
}

class _EmbeddedDisplayState extends State<EmbeddedDisplay> {
  final _frames = EmbeddedFrames();

  @override
  void initState() {
    super.initState();
    _frames.onFailure = () => widget.onFailure?.call();
    _frames.configure(widget.state);
  }

  @override
  void didUpdateWidget(covariant EmbeddedDisplay oldWidget) {
    super.didUpdateWidget(oldWidget);
    _frames.configure(widget.state);
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      _frames.setVisible(ModalRoute.of(context)?.isCurrent ?? true);
      final source = switch (widget.state['model']) {
        'dpx910' => const Size(1839, 855),
        DeckImage.pygame770 => const Size(960, 480),
        _ => const Size(1774, 887),
      };
      final factor = math.min(
        bounds.maxWidth / source.width,
        bounds.maxHeight / source.height,
      );
      final pixelScale = math.min(
        1.0,
        factor * MediaQuery.devicePixelRatioOf(context),
      );
      _frames.viewport(
        math.max(1, (source.width * pixelScale).round()),
        math.max(1, (source.height * pixelScale).round()),
      );
      return ColoredBox(
        color: Colors.black,
        child: ListenableBuilder(
          listenable: _frames,
          builder: (context, _) => _frames.image != null
              ? RawImage(
                  image: _frames.image,
                  fit: BoxFit.contain,
                  filterQuality: FilterQuality.low,
                )
              : Center(
                  child: Text(
                    widget.state['error']?.toString() ??
                        _frames.error ??
                        '表示を準備しています…',
                    style: const TextStyle(
                      color: Color(0xFF7FACAA),
                      fontSize: 13,
                    ),
                  ),
                ),
        ),
      );
    },
  );

  @override
  void dispose() {
    _frames.dispose();
    super.dispose();
  }
}
