package com.android.settings;

import android.os.Bundle;
import androidx.preference.PreferenceFragmentCompat;

public class MiuiSettingsPreferenceFragment extends PreferenceFragmentCompat {
    public MiuiSettingsPreferenceFragment() {}
    public int getMetricsCategory() { return 0; }
    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {}
}
