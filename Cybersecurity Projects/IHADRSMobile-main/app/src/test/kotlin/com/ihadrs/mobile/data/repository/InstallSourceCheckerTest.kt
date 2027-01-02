package com.ihadrs.mobile.data.repository

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class InstallSourceCheckerTest {
    private val checker = InstallSourceChecker(
        mapOf(
            "com.android.vending" to setOf("google-key"),
            "com.google.android.packageinstaller" to setOf("google-key"),
            "com.facebook.system" to setOf("facebook-system-key"),
            "com.miui.home" to setOf("xiaomi-key")
        )
    )

    private val in2026 = 1_780_000_000_000L

    private fun isUnknown(installer: String?, vararg keys: String) =
        checker.isUnknownSource(installer, keys.toSet(), in2026)

    @Test
    fun apkOpenedByHandIsUnknown() {
        assertTrue(isUnknown("com.google.android.packageinstaller", "someone"))
        assertTrue(isUnknown("com.android.packageinstaller", "someone"))
        assertTrue(isUnknown("com.google.android.apps.nbu.files", "someone"))
        assertTrue(isUnknown("com.android.shell", "someone"))
    }

    @Test
    fun missingInstallerIsUnknown() {
        assertTrue(isUnknown(null, "someone"))
    }

    @Test
    fun playStoreAppIsTrusted() {
        assertFalse(isUnknown("com.android.vending", "someone"))
    }

    @Test
    fun storeThatDidNotComeWithThePhoneIsNotTrusted() {
        assertTrue(isUnknown("com.huawei.appmarket", "someone"))
    }

    @Test
    fun appSignedByThePhonesOwnVendorsIsTrusted() {
        assertFalse(isUnknown(null, "xiaomi-key"))
        assertTrue(isUnknown(null, "xiaomi-key", "someone"))
    }

    @Test
    fun facebookFromItsPreinstalledInstallerIsTrusted() {
        assertFalse(isUnknown("com.facebook.system", "facebook-app-key"))
    }

    @Test
    fun appAddedAtTheFactoryIsTrustedUntilItIsReplaced() {
        val in1971 = 55_000_000_000L
        assertFalse(checker.isUnknownSource(null, setOf("someone"), in1971))
        assertTrue(checker.isUnknownSource(null, setOf("someone"), in2026))
        assertTrue(checker.isUnknownSource(null, setOf("someone"), 0L))
    }

    @Test
    fun appWithUnreadableCertificateIsUnknown() {
        assertTrue(isUnknown(null))
    }

    @Test
    fun androidsPublicTestKeysAreRecognised() {
        assertTrue(isPublicTestKey("..CN=Android..android@android.com..".toByteArray()))
        assertFalse(isPublicTestKey("..CN=Android, O=Google Inc...".toByteArray()))
    }
}
