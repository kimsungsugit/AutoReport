package com.autoreport.recorder;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** 폰을 다시 켜거나 앱을 새로 깔면 주기 동기화와 알람을 다시 건다. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent intent) {
        Sync.scheduleJob(c);
        Sync.scheduleAlarms(c);
    }
}
