package com.autoreport.recorder;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** 알림 버튼이 여는 투명 화면. 앱이 앞에 있는 순간에 녹음 서비스를 켜고(안드로이드 마이크 제한) 바로 닫는다. */
public class RecordActivity extends Activity {
    static final String START = "com.autoreport.recorder.START";
    static final String STOP = "com.autoreport.recorder.STOP";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent in = getIntent();
        String id = in.getStringExtra("id");
        Notify.cancelMeeting(this, id);
        Intent svc = new Intent(this, RecordService.class).setAction(in.getAction())
                .putExtra("id", id).putExtra("name", in.getStringExtra("name"));
        if (START.equals(in.getAction())) startForegroundService(svc);
        else startService(svc);
        finish();
    }
}
