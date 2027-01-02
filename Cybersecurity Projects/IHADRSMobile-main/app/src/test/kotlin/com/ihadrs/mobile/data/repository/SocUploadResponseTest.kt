package com.ihadrs.mobile.data.repository

import com.ihadrs.mobile.data.remote.SocUploadResult
import com.ihadrs.mobile.data.remote.parseUploadSuccess
import org.junit.Assert.assertEquals
import org.junit.Test

class SocUploadResponseTest {
    @Test
    fun rejectedAlertsAreReported() {
        val body = """{"alert_ids":["x"],"rejected":[{"index":1,"error":"category: too short"}]}"""
        assertEquals(SocUploadResult.Success(listOf("x"), mapOf(1 to "category: too short")), parseUploadSuccess(body))
    }

    @Test
    fun olderServersWithoutRejectedStillWork() {
        assertEquals(SocUploadResult.Success(listOf("x"), emptyMap()), parseUploadSuccess("""{"alert_ids":["x"]}"""))
        assertEquals(SocUploadResult.Success(emptyList(), emptyMap()), parseUploadSuccess(""))
    }
}
