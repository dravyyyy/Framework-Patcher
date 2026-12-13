package androidx.preference;

import android.content.Context;

public class Preference {
    public interface OnPreferenceChangeListener {
        boolean onPreferenceChange(Preference preference, Object newValue);
    }
    public interface OnPreferenceClickListener {
        boolean onPreferenceClick(Preference preference);
    }

    public Preference(Context context) {}
    public void setKey(String key) {}
    public String getKey() { return null; }
    public void setTitle(CharSequence title) {}
    public void setSummary(CharSequence summary) {}
    public void setFragment(String fragment) {}
    public void setPersistent(boolean persistent) {}
    public void setIconSpaceReserved(boolean iconSpaceReserved) {}
    public void setOnPreferenceChangeListener(OnPreferenceChangeListener l) {}
    public void setOnPreferenceClickListener(OnPreferenceClickListener l) {}
}
