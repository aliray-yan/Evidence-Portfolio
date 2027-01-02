package com.ihadrs.mobile.data.repository

/**
 * Decides whether an app came from somewhere other than an app store.
 *
 * Package names prove nothing, because anyone can name an app `com.google.something`. So a store
 * counts only if it came with the phone, and an app installed any other way is trusted only if
 * it is signed with the same key as an app that came with the phone, or was added at the factory.
 *
 * @param preinstalled the signing certificates of each app that came with the phone
 */
internal class InstallSourceChecker(private val preinstalled: Map<String, Set<String>>) {
    private val vendorCertificates = preinstalled.values.flatten().toSet()

    fun isUnknownSource(installer: String?, certificates: Set<String>, lastUpdateTime: Long): Boolean {
        val fromStore = installer in appStores && installer in preinstalled
        val signedByVendor = certificates.isNotEmpty() && vendorCertificates.containsAll(certificates)
        // Zero means the time could not be read.
        val addedAtFactory = lastUpdateTime in 1 until ANDROID_8_RELEASE
        return !fromStore && !signedByVendor && !addedAtFactory
    }

    private companion object {
        /**
         * August 2017, the oldest Android this app runs on. An earlier install date means the phone's
         * clock had not been set yet, so the app was added at the factory. Updating it resets the date.
         */
        const val ANDROID_8_RELEASE = 1_503_273_600_000L

        val appStores = setOf(
            "com.android.vending",
            "com.sec.android.app.samsungapps",
            "com.xiaomi.mipicks",
            "com.huawei.appmarket",
            "com.hihonor.appmarket",
            "com.heytap.market",
            "com.oppo.market",
            "com.vivo.appstore",
            "com.facebook.system" // Facebook's own installer, which comes with many phones
        )
    }
}

/** Some cheap phones sign system apps with Android's published test keys, which anyone can use. */
internal fun isPublicTestKey(certificate: ByteArray): Boolean =
    String(certificate, Charsets.ISO_8859_1).contains("android@android.com")
