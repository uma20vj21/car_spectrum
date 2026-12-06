import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';

/// Common Android preference, visible before any settings tab is selected.
class KeySoundControls extends StatelessWidget {
  const KeySoundControls({super.key, required this.lab});
  final LabController lab;
  @override
  Widget build(BuildContext context) {
    final message = lab.state['button_sound']?['message'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          title: const Text('操作音 / BEEP'),
          value: lab.keySounds,
          onChanged: lab.ready ? lab.setKeySounds : null,
        ),
        AnimatedSize(
          duration: const Duration(milliseconds: 200),
          alignment: Alignment.topLeft,
          child: lab.keySounds
              ? Padding(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 12,
                        runSpacing: 4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          const Text('操作音の音量'),
                          SegmentedButton<String>(
                            segments: const [
                              ButtonSegment(value: 'Low', label: Text('小')),
                              ButtonSegment(value: 'Mid', label: Text('中')),
                              ButtonSegment(value: 'High', label: Text('大')),
                            ],
                            selected: {lab.keySoundLevel},
                            onSelectionChanged: lab.ready
                                ? (values) => lab.setKeySoundLevel(values.first)
                                : null,
                          ),
                          TextButton.icon(
                            onPressed: lab.ready
                                ? () => lab.command('key_sound')
                                : null,
                            icon: const Icon(Icons.volume_up),
                            label: const Text('試聴'),
                          ),
                        ],
                      ),
                      if (message is String && message.isNotEmpty)
                        Text(
                          message,
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                    ],
                  ),
                )
              : const SizedBox.shrink(),
        ),
      ],
    );
  }
}
