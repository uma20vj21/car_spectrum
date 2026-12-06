import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:car_spectrum/widgets/dsp_route_status.dart';

void main() {
  testWidgets(
    'connection alone never claims processing and a missing module is explicit',
    (tester) async {
      Future<void> show(Map state) => tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: DspRouteStatus(status: state, version: '3.3.3'),
          ),
        ),
      );
      await show({'installed': false});
      expect(find.textContaining('共通DSP未導入'), findsOneWidget);
      expect(find.textContaining('3.3.3'), findsOneWidget);
      await show({'installed': true, 'connected': true});
      expect(find.textContaining('再生待ち'), findsOneWidget);
      expect(find.textContaining('適用中'), findsNothing);
      await show({'installed': true, 'connected': true, 'processing': true});
      expect(find.textContaining('適用中'), findsOneWidget);
      await show({
        'installed': true,
        'processing': true,
        'route_unconfirmed': true,
      });
      expect(find.textContaining('出力経路を確認'), findsOneWidget);
    },
  );
}
