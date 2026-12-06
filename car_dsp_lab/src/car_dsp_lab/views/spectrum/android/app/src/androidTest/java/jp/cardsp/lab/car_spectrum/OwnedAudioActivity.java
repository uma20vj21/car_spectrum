package jp.cardsp.lab.car_spectrum;

import android.app.Activity;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.os.Bundle;
import android.os.Handler;
import android.widget.TextView;

/** Test-APK-only foreign UID source, deliberately independent of app libraries. */
public class OwnedAudioActivity extends Activity {
    private AudioTrack track;
    private android.media.audiofx.Equalizer equalizer;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        TextView text = new TextView(this);
        text.setText("CAR DSP LAB · owned synthetic PCM");
        setContentView(text);
        track = makeTrack(getIntent().getBooleanExtra("low_latency", false));
        if (getIntent().getBooleanExtra("session_eq", false)) {
            equalizer = new android.media.audiofx.Equalizer(0, track.getAudioSessionId());
            equalizer.setEnabled(true);
        }
        short[] pcm = samples();
        if (getIntent().getBooleanExtra("continuous", false)) {
            for (int frame=0; frame<pcm.length/2; frame++) {
                short x=(short)(3000*Math.sin(2*Math.PI*1000*frame/48000));
                pcm[frame*2]=x; pcm[frame*2+1]=x;
            }
        }
        if (track.write(pcm, 0, pcm.length) != pcm.length) throw new IllegalStateException("PCM write failed");
        track.play();
        new Handler(getMainLooper()).postDelayed(this::finish, 7800);
    }
    @Override public void onDestroy() {
        if (equalizer != null) equalizer.release();
        equalizer = null;
        if (track != null) track.release();
        track = null;
        super.onDestroy();
    }
    public static short[] samples() {
        short[] pcm = new short[48000 * 7 * 2];
        for (int frame = 4800; frame < 24000; frame++) {
            double l = Math.sin(2 * Math.PI * 123 * frame / 48000) * .025
                + Math.sin(2 * Math.PI * 3001 * frame / 48000) * .012;
            pcm[frame * 2] = (short) (l * 32768);
            pcm[frame * 2 + 1] = (short) (-l * .4 * 32768);
        }
        pcm[48000] = 19660; pcm[48001] = -9830;
        return pcm;
    }
    public static AudioTrack makeTrack() {
        return makeTrack(false);
    }
    public static AudioTrack makeTrack(boolean lowLatency) {
        return new AudioTrack.Builder()
            .setPerformanceMode(lowLatency ? AudioTrack.PERFORMANCE_MODE_LOW_LATENCY : AudioTrack.PERFORMANCE_MODE_NONE)
            .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(new AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(48000 * 7 * 4).build();
    }
}
