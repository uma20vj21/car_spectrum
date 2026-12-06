import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ]);
  runApp(const EnvironmentProbe());
}

class EnvironmentProbe extends StatefulWidget {
  const EnvironmentProbe({super.key});
  @override
  State<EnvironmentProbe> createState() => _EnvironmentProbeState();
}

class _EnvironmentProbeState extends State<EnvironmentProbe> {
  int taps = 0;
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'CAR DSP LAB · Android環境確認',
    theme: ThemeData.dark(useMaterial3: true).copyWith(
      colorScheme: ColorScheme.fromSeed(
        seedColor: const Color(0xFF39CFFF),
        brightness: Brightness.dark,
      ),
      scaffoldBackgroundColor: const Color(0xFF080B15),
    ),
    home: Builder(
      builder: (context) {
        final size = MediaQuery.sizeOf(context);
        return Scaffold(
          body: SafeArea(
            child: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    Icons.check_circle_outline,
                    size: 48,
                    color: Color(0xFF48E4B8),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'CAR DSP LAB',
                    style: TextStyle(
                      fontSize: 28,
                      letterSpacing: 4,
                      color: Color(0xFFD5FAFF),
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text('Android 環境確認用', style: TextStyle(fontSize: 18)),
                  const SizedBox(height: 8),
                  Text(
                    '${size.width.round()} × ${size.height.round()} dp'
                    ' / ${size.width > size.height ? '横画面' : '縦画面'}',
                  ),
                  const SizedBox(height: 18),
                  FilledButton.tonal(
                    onPressed: () => setState(() => taps++),
                    child: Text('タップ確認: $taps'),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    ),
  );
}
