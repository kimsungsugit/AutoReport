package com.autoreport.recorder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;

/**
 * 킴스 허브 폰 앱 › 회의 › [지금 녹음]이 여는 링크(autoreport-rec://start?name=제목, autoreport-rec://stop).
 * 어느 웹 페이지든 이 링크를 열 수 있으므로 시작·종료 모두 이 화면에서 한 번 더 묻는다.
 */
public class LinkActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Uri uri = getIntent() == null ? null : getIntent().getData();
        String host = uri == null || uri.getHost() == null ? "" : uri.getHost();
        if ("start".equals(host)) {
            if (RecordService.isRecording()) askStop("이미 녹음 중입니다");
            else askStart(clean(uri.getQueryParameter("name")));
        } else if ("stop".equals(host)) {
            if (RecordService.isRecording()) askStop("녹음을 끝낼까요?");
            else done("지금은 녹음 중이 아닙니다");
        } else {
            finish();
        }
    }

    private static String clean(String raw) {
        String s = raw == null ? "" : raw.replaceAll("[\\p{Cntrl}]", " ").trim();
        if (s.length() > 40) s = s.substring(0, 40).trim();
        return s.isEmpty() ? "회의" : s;
    }

    private void askStart(String name) {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("지금 녹음할까요?")
                .setMessage(name + "\n\n끝낼 때는 알림의 [녹음 종료]를 누르세요.")
                .setPositiveButton("녹음 시작", (d, w) -> {
                    startForegroundService(new Intent(this, RecordService.class).setAction(RecordActivity.START)
                            .putExtra("id", "manual").putExtra("name", name));
                    done("녹음을 시작했습니다");
                })
                .setNegativeButton("취소", (d, w) -> finish())
                .setOnCancelListener(d -> finish())
                .show();
    }

    private void askStop(String title) {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(title)
                .setMessage("녹음은 PC로 넘어가 회의록이 됩니다.")
                .setPositiveButton("녹음 종료", (d, w) -> {
                    startService(new Intent(this, RecordService.class).setAction(RecordActivity.STOP).putExtra("id", "manual"));
                    done("녹음을 끝냈습니다");
                })
                .setNegativeButton("계속 녹음", (d, w) -> finish())
                .setOnCancelListener(d -> finish())
                .show();
    }

    private void done(String msg) {
        Toast.makeText(getApplicationContext(), msg, Toast.LENGTH_SHORT).show();
        finish();
    }
}
