package com.ihadrs.mobile.data.repository

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

class SocAlertIdTest {
    private val threat = "app-risk-com.example"

    @Test
    fun samePhoneAndThreatKeepTheSameId() {
        assertEquals(socAlertId("android-a1", threat), socAlertId("android-a1", threat))
    }

    @Test
    fun sameThreatOnTwoPhonesGetsDifferentIds() {
        assertNotEquals(socAlertId("android-a1", threat), socAlertId("android-b2", threat))
    }

    @Test
    fun androidIdIsUsedWhenAvailable() {
        assertEquals("android-a1", socDeviceId("a1") { error("fallback must not be used") })
    }

    @Test
    fun missingAndroidIdUsesTheFallback() {
        assertEquals("android-random", socDeviceId(null) { "random" })
        assertEquals("android-random", socDeviceId(" ") { "random" })
    }
}
