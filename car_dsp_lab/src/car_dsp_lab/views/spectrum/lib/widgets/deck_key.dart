import 'package:flutter/material.dart';
import 'package:flutter/gestures.dart';

import 'repeat_press.dart';

/// Compact controls live inside the receiver's glass frame.
class DeckKey extends StatelessWidget {
  const DeckKey({
    super.key,
    required this.label,
    required this.icon,
    required this.onPressed,
    this.onLongPress,
    this.onRepeat,
    this.selected = false,
    this.detail,
    this.hint,
    this.stacked = false,
    this.height = 44,
  });
  final String label;
  final IconData icon;
  final VoidCallback? onPressed;
  final VoidCallback? onLongPress;
  final VoidCallback? onRepeat;
  final bool selected;
  final bool stacked;
  final double height;
  final String? detail, hint;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: hint ?? label,
    triggerMode: onLongPress != null ? TooltipTriggerMode.manual : null,
    child: RepeatPress(
      start: onPressed,
      repeat: onRepeat,
      child: SizedBox(
        height: height,
        child: RawGestureDetector(
          gestures: {
            if (onLongPress != null)
              LongPressGestureRecognizer:
                  GestureRecognizerFactoryWithHandlers<
                    LongPressGestureRecognizer
                  >(
                    () => LongPressGestureRecognizer(
                      duration: const Duration(seconds: 1),
                    ),
                    (instance) => instance.onLongPress = onLongPress,
                  ),
          },
          child: FilledButton.tonal(
            style: FilledButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
              backgroundColor: selected
                  ? const Color(0xFF17495D)
                  : const Color(0xFF141F2C),
              foregroundColor: const Color(0xFFD5F0FA),
              disabledBackgroundColor: const Color(0xFF151B24),
              disabledForegroundColor: const Color(0xFF68727D),
              side: BorderSide(
                color: selected
                    ? const Color(0xFF39CFFF)
                    : const Color(0xFF2B3949),
              ),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(8),
              ),
            ),
            onPressed: onPressed,
            child: stacked
                ? Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(icon, size: 16),
                      const SizedBox(height: 3),
                      Text(
                        label,
                        maxLines: 1,
                        style: const TextStyle(fontSize: 12),
                      ),
                      if (detail != null)
                        Text(
                          detail!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 10,
                            color: Color(0xFF92ADB9),
                          ),
                        ),
                    ],
                  )
                : Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      if (!label.startsWith('音量')) ...[
                        Icon(icon, size: 18),
                        const SizedBox(width: 6),
                      ],
                      Flexible(
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            Text(
                              label,
                              maxLines: 1,
                              style: const TextStyle(fontSize: 12),
                            ),
                            if (detail != null)
                              Text(
                                detail!,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 10),
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
          ),
        ),
      ),
    ),
  );
}
