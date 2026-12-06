import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import 'display_controls.dart';
import 'lab_controls.dart';
import 'settings_controls.dart';
import '../controllers/source_controller.dart';

/// Touch panels preserve the large spectrum and all existing LAB operations.
class ControlPanel extends StatelessWidget {
  const ControlPanel({
    super.key,
    required this.lab,
    required this.section,
    required this.onText,
    this.sources,
    this.openMusic,
    this.musicSettings,
  });
  final LabController lab;
  final int section;
  final ValueChanged<String> onText;
  final SourceController? sources;
  final VoidCallback? openMusic;
  final VoidCallback? musicSettings;
  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: lab.state['platform'] == 'android'
        ? EdgeInsets.zero
        : const EdgeInsets.all(18),
    child: SizedBox(
      width: 1000,
      height:
          MediaQuery.sizeOf(context).height *
          (lab.state['platform'] == 'android' ? 1 : .90),
      child: AnimatedBuilder(
        animation: lab,
        builder: (context, _) => Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 8, 8),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      [
                        'DSP / 音場',
                        'EQ / イコライザー',
                        'ファイル',
                        '設定',
                        'SPEANA / クロスライト',
                      ][section],
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  SizedBox(
                    width: 56,
                    height: 56,
                    child: IconButton(
                      tooltip: '閉じる',
                      onPressed: () {
                        lab.feedback();
                        Navigator.pop(context);
                      },
                      icon: const Icon(Icons.close),
                    ),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: section == 4
                  ? DisplayControls(lab: lab)
                  : section == 3
                  ? SettingsControls(
                      lab: lab,
                      sources: sources,
                      openMusic: openMusic,
                      musicSettings: musicSettings,
                    )
                  : LabControls(lab: lab, onText: onText, section: section),
            ),
          ],
        ),
      ),
    ),
  );
}
