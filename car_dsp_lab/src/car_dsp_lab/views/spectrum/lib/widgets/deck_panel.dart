import 'dart:math' as math;

import 'package:flutter/material.dart';

/// Volume on the left, transport above POSI, and a single bottom control rail.
class DeckPanel extends StatelessWidget {
  const DeckPanel({
    super.key,
    required this.display,
    required this.volumeUp,
    required this.volumeDown,
    this.radioUp,
    this.radioDown,
    required this.transport,
    required this.controls,
    this.compact = false,
    this.insetDisplay = false,
  });
  final Widget display, volumeUp, volumeDown;
  final Widget? radioUp, radioDown;
  final List<Widget> transport, controls;
  final bool compact;
  final bool insetDisplay;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, available) {
      // Grow controls with the available window; the spectrum uses both axes
      // freely, so wide monitors do not add a fixed-aspect letterbox.
      final scale = math
          .min(available.maxWidth / 1056, available.maxHeight / 592)
          .clamp(compact ? 0.75 : 1.0, 2.5);
      Widget control(Widget child, double width, double height) => SizedBox(
        width: width,
        height: height,
        child: FittedBox(
          fit: BoxFit.fill,
          child: SizedBox(
            width: width / scale,
            height: height / scale,
            child: child,
          ),
        ),
      );
      return Column(
        children: [
          Expanded(
            child: LayoutBuilder(
              builder: (context, bounds) {
                final sideWidth = compact
                    ? 104.0
                    : (bounds.maxWidth * .09).clamp(64.0 * scale, 96.0 * scale);
                final volumeHeight = compact
                    ? 48.0
                    : (bounds.maxHeight * .13).clamp(
                        48.0 * scale,
                        82.0 * scale,
                      );
                final transportWidth = compact
                    ? 118.0
                    : (bounds.maxWidth * .135).clamp(
                        100.0 * scale,
                        144.0 * scale,
                      );
                return Stack(
                  fit: StackFit.expand,
                  children: [
                    if (insetDisplay)
                      Padding(
                        padding: EdgeInsets.only(
                          left: 24 * scale + sideWidth,
                          right: 26 * scale + transportWidth,
                        ),
                        child: display,
                      )
                    else
                      display,
                    Positioned(
                      left: 10 * scale,
                      top: bounds.maxHeight * .075,
                      width: sideWidth,
                      child: Column(
                        children: [
                          if (radioUp != null) ...[
                            control(
                              radioUp!,
                              sideWidth,
                              compact ? 48 : 44 * scale,
                            ),
                            SizedBox(height: 6 * scale),
                            control(
                              radioDown!,
                              sideWidth,
                              compact ? 48 : 44 * scale,
                            ),
                            SizedBox(height: 10 * scale),
                          ],
                          if (compact)
                            Row(
                              children: [
                                control(volumeUp, 48, 48),
                                const SizedBox(width: 8),
                                control(volumeDown, 48, 48),
                              ],
                            )
                          else ...[
                            control(volumeUp, sideWidth, volumeHeight),
                            SizedBox(height: 12 * scale),
                            control(volumeDown, sideWidth, volumeHeight),
                          ],
                        ],
                      ),
                    ),
                    Positioned(
                      right: 12 * scale,
                      top: bounds.maxHeight * .065,
                      width: transportWidth,
                      child: compact
                          ? Wrap(
                              spacing: 6,
                              runSpacing: 6,
                              children: [
                                for (final key in transport)
                                  control(key, (transportWidth - 6) / 2, 48),
                              ],
                            )
                          : Column(
                              children: [
                                for (var i = 0; i < transport.length; i++) ...[
                                  if (i > 0) SizedBox(height: 6 * scale),
                                  control(
                                    transport[i],
                                    transportWidth,
                                    compact ? 48 : 44 * scale,
                                  ),
                                ],
                              ],
                            ),
                    ),
                  ],
                );
              },
            ),
          ),
          SizedBox(height: 10 * scale),
          Row(
            children: [
              for (var i = 0; i < controls.length; i++) ...[
                if (i > 0) SizedBox(width: 6 * scale),
                Expanded(
                  child: LayoutBuilder(
                    builder: (context, slot) =>
                        control(controls[i], slot.maxWidth, 64 * scale),
                  ),
                ),
              ],
            ],
          ),
        ],
      );
    },
  );
}
