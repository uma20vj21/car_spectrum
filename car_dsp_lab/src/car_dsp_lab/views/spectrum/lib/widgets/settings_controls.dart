import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import 'lab_controls.dart';
import 'display_controls.dart';
import 'dsp_controls.dart';
import 'source_controls.dart';
import 'key_sound_controls.dart';
import '../controllers/source_controller.dart';

/// Preferences and user adjustments are separate from the main mode buttons.
class SettingsControls extends StatelessWidget {
  const SettingsControls({
    super.key,
    required this.lab,
    this.sources,
    this.openMusic,
    this.musicSettings,
  });
  final LabController lab;
  final SourceController? sources;
  final VoidCallback? openMusic;
  final VoidCallback? musicSettings;
  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: sources == null ? 4 : 5,
    child: Column(
      children: [
        if (lab.state['platform'] == 'android') KeySoundControls(lab: lab),
        if (lab.state['platform'] != 'android')
          SwitchListTile(
            title: const Text('操作音 / BEEP'),
            value: lab.keySounds,
            onChanged: lab.ready ? lab.setKeySounds : null,
          ),
        TabBar(
          isScrollable: lab.state['platform'] == 'android',
          tabAlignment: lab.state['platform'] == 'android'
              ? TabAlignment.start
              : null,
          onTap: (_) => lab.feedback(),
          tabs: [
            const Tab(text: 'DSP設定'),
            const Tab(text: 'ユーザーEQ'),
            const Tab(text: 'スペアナ / 表示'),
            if (sources != null) const Tab(text: 'ソース'),
            const Tab(text: '機器 / 診断'),
          ],
        ),
        Expanded(
          child: TabBarView(
            children: [
              DspControls(lab: lab),
              LabControls(lab: lab, onText: (_) {}, section: 5),
              DisplayControls(lab: lab),
              if (sources != null)
                SourceControls(
                  sources: sources!,
                  open: openMusic!,
                  musicSettings: musicSettings,
                ),
              LabControls(lab: lab, onText: (_) {}, section: 3),
            ],
          ),
        ),
      ],
    ),
  );
}
