package androidx.preference;

import android.os.Bundle;
import androidx.fragment.app.Fragment;

public abstract class PreferenceFragmentCompat extends Fragment {
    public PreferenceFragmentCompat() {}
    public PreferenceManager getPreferenceManager() { return null; }
    public void setPreferenceScreen(PreferenceScreen preferenceScreen) {}
    public PreferenceScreen getPreferenceScreen() { return null; }
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {}
}
