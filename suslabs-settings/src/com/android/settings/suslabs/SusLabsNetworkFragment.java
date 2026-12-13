package com.android.settings.suslabs;

import android.content.Context;

import androidx.preference.CheckBoxPreference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

public class SusLabsNetworkFragment extends BaseSusLabsFragment {

    private CheckBoxPreference swAdGuard;
    private CheckBoxPreference swMiuiAds;

    @Override
    protected String getPageTitle() {
        return "Network & Privacy";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catPriv = addCategory(ctx, screen, "Ad-Block & Privacy");
        swAdGuard = addSwitch(ctx, catPriv,
                "Private DNS (AdGuard)",
                "Route DNS through dns.adguard-dns.com for system-wide ad blocking",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setAdGuardDns(c, checked);
                    if (!ok) postToast("Failed to update Private DNS");
                }));
        swMiuiAds = addSwitch(ctx, catPriv,
                "Disable MIUI system ads & logs",
                "Turn off personalized ad flags and diagnostic log uploads",
                false,
                (checked) -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.setMiuiAdsDisabled(c, checked);
                    if (!ok) postToast("Failed to update ad preferences");
                }));

        PreferenceCategory catNet = addCategory(ctx, screen, "Cellular & 5G");
        addAction(ctx, catNet,
                "Hidden 5G & Radio Info",
                "Open *#*#4636#*#* phone testing & NR-only 5G lock menu",
                () -> {
                    Context c = getContext();
                    if (c == null || !SusLabsStore.openRadioInfo(c)) {
                        postToast("RadioInfo activity not found on this ROM");
                    }
                });
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final boolean ag = SusLabsStore.isAdGuardDnsEnabled(c);
            final boolean ads = SusLabsStore.isMiuiAdsDisabled(c);
            runUi(() -> {
                suppressListeners = true;
                if (swAdGuard != null) swAdGuard.setChecked(ag);
                if (swMiuiAds != null) swMiuiAds.setChecked(ads);
                suppressListeners = false;
            });
        });
    }
}
