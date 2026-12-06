import 'package:car_spectrum/controllers/android_backend.dart';
import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/controllers/music_controller.dart';
import 'package:car_spectrum/controllers/source_controller.dart';
import 'package:car_spectrum/models/music_service.dart';
import 'package:car_spectrum/widgets/library_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class LibraryBackend extends AndroidBackend {
  final calls = <String>[];
  @override
  Future<Map<String, dynamic>> command(
    String method,
    Map<String, dynamic> params,
  ) async {
    calls.add('$method:${params['id'] ?? ''}');
    return {'state': {}};
  }
}

void main() {
  testWidgets(
    'Library search never pauses playback and a row starts the selected item',
    (tester) async {
      final backend = LibraryBackend();
      final lab = LabController(startBackend: false, androidBackend: backend)
        ..ready = true;
      lab.state = {
        'library': {
          'tracks': [
            {'id': 'one', 'title': 'First song', 'artist': 'AAA'},
            {'id': 'two', 'title': 'Second song', 'artist': 'BBB'},
          ],
        },
      };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: LibraryPanel(lab: lab)),
        ),
      );
      await tester.enterText(find.byType(TextField), 'bbb');
      await tester.pump();
      expect(find.text('First song'), findsNothing);
      expect(find.text('Second song'), findsOneWidget);
      expect(backend.calls, isEmpty);
      await tester.tap(find.text('Second song'));
      await tester.pump();
      expect(backend.calls, ['library_play:two']);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  test(
    'Reselecting the current app source never sends pause or select',
    () async {
      final backend = LibraryBackend();
      final music = MusicController(androidBackend: backend);
      var pauses = 0;
      final sources = SourceController(
        music: music,
        persist: false,
        beforeSwitch: () async {
          pauses++;
        },
      );
      await sources.selectProvider(MusicService.local);
      expect(pauses, 1);
      expect(backend.calls, ['music_select:']);
      await sources.selectProvider(MusicService.local);
      expect(pauses, 1);
      expect(backend.calls, ['music_select:']);
      sources.dispose();
      music.dispose();
    },
  );
}
