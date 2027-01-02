package com.ihadrs.mobile.data.repository

import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.os.Build
import com.ihadrs.mobile.data.local.dao.AppInfoDao
import com.ihadrs.mobile.data.local.entities.AppInfoEntity
import com.ihadrs.mobile.data.models.AppInfo
import com.ihadrs.mobile.data.models.TimelineEventType
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext

@Singleton
class AppRepository @Inject constructor(
    @ApplicationContext private val context: Context,
    private val dao: AppInfoDao,
    private val timelineRepository: TimelineRepository
) {
    fun observeApps(): Flow<List<AppInfo>> = dao.observeApps().map { apps -> apps.map { it.toModel() } }
    fun observeApp(packageName: String): Flow<AppInfo?> = dao.observeApp(packageName).map { it?.toModel() }
    fun observeAppCount(): Flow<Int> = dao.observeCount()

    suspend fun refreshInstalledApps(): List<AppInfo> = withContext(Dispatchers.IO) {
        val pm = context.packageManager
        val cachedApps = dao.getApps().associateBy { it.packageName }
        val installed = pm.getInstalledApplications(PackageManager.GET_META_DATA).map { app ->
            app to runCatching {
                pm.getPackageInfo(app.packageName, PackageManager.GET_PERMISSIONS or certificateFlag)
            }.getOrNull()
        }
        val sourceChecker = InstallSourceChecker(
            installed.filter { (app, _) -> app.isSystemApp() }.associate { (app, packageInfo) ->
                app.packageName to certificatesOf(packageInfo)
                    .filterNot { isPublicTestKey(it.toByteArray()) }
                    .map { it.toCharsString() }
                    .toSet()
            }
        )
        val apps = installed.map { (app, packageInfo) ->
            val permissions = packageInfo?.requestedPermissions?.toList().orEmpty()
            val systemApp = app.isSystemApp()
            val fromUnknownSource = !systemApp &&
                app.packageName != context.packageName &&
                sourceChecker.isUnknownSource(
                    installerOf(pm, app.packageName),
                    certificatesOf(packageInfo).map { it.toCharsString() }.toSet(),
                    packageInfo?.lastUpdateTime ?: 0L
                )
            AppInfoEntity(
                packageName = app.packageName,
                appName = pm.getApplicationLabel(app).toString(),
                versionName = packageInfo?.versionName,
                installTime = packageInfo?.firstInstallTime ?: 0L,
                updateTime = packageInfo?.lastUpdateTime ?: 0L,
                requestedPermissions = permissions,
                riskScore = calculateRiskScore(permissions, fromUnknownSource, systemApp),
                fromUnknownSource = fromUnknownSource,
                systemApp = systemApp
            )
        }
        apps.forEach { app ->
            val cached = cachedApps[app.packageName] ?: return@forEach
            val oldPermissions = cached.requestedPermissions.toSet()
            val newPermissions = app.requestedPermissions.toSet()
            if (oldPermissions != newPermissions) {
                val added = (newPermissions - oldPermissions).size
                val removed = (oldPermissions - newPermissions).size
                timelineRepository.record(
                    type = TimelineEventType.PERMISSION_CHANGED,
                    title = "Permissions changed",
                    detail = "${app.appName}: $added added, $removed removed",
                    packageName = app.packageName
                )
            }
        }
        dao.upsertAll(apps)
        apps.map { it.toModel() }
    }

    suspend fun getCachedApps(): List<AppInfo> = dao.getApps().map { it.toModel() }

    /** The app that really performed the install. A missing one is treated as unknown by the caller. */
    private fun installerOf(pm: PackageManager, packageName: String): String? = runCatching {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            // Not installingPackageName: the installing app can set that to any name it likes.
            pm.getInstallSourceInfo(packageName).initiatingPackageName
        } else {
            @Suppress("DEPRECATION")
            pm.getInstallerPackageName(packageName)
        }
    }.getOrNull()

    @Suppress("DEPRECATION")
    private fun certificatesOf(packageInfo: PackageInfo?): List<Signature> {
        val signatures = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            packageInfo?.signingInfo?.apkContentsSigners
        } else {
            packageInfo?.signatures
        }
        return signatures?.toList().orEmpty()
    }

    private fun ApplicationInfo.isSystemApp(): Boolean =
        (flags and ApplicationInfo.FLAG_SYSTEM) != 0 || (flags and ApplicationInfo.FLAG_UPDATED_SYSTEM_APP) != 0

    private fun calculateRiskScore(
        permissions: List<String>,
        fromUnknownSource: Boolean,
        systemApp: Boolean
    ): Int {
        val criticalSignals = listOf(
            "BIND_ACCESSIBILITY_SERVICE",
            "REQUEST_INSTALL_PACKAGES",
            "SYSTEM_ALERT_WINDOW",
            "READ_SMS",
            "RECEIVE_SMS",
            "SEND_SMS"
        )
        val highSignals = listOf(
            "RECORD_AUDIO",
            "CAMERA",
            "ACCESS_FINE_LOCATION",
            "READ_CONTACTS",
            "READ_CALL_LOG"
        )
        val mediumSignals = listOf(
            "ACCESS_COARSE_LOCATION",
            "READ_CALENDAR",
            "WRITE_CALENDAR",
            "READ_EXTERNAL_STORAGE",
            "READ_MEDIA_IMAGES",
            "READ_MEDIA_VIDEO"
        )
        val criticalScore = permissions.countMatches(criticalSignals) * 12
        val highScore = permissions.countMatches(highSignals) * 6
        val mediumScore = permissions.countMatches(mediumSignals) * 3
        val sourceScore = if (fromUnknownSource) 35 else 0
        val trustAdjustment = when {
            systemApp -> -25
            !fromUnknownSource -> -10
            else -> 0
        }
        val cap = when {
            systemApp -> 35
            !fromUnknownSource -> 60
            else -> 100
        }
        return (criticalScore + highScore + mediumScore + sourceScore + trustAdjustment).coerceIn(0, cap)
    }

    private fun List<String>.countMatches(signals: List<String>): Int =
        count { permission -> signals.any { signal -> permission.contains(signal) } }

    private companion object {
        @Suppress("DEPRECATION")
        val certificateFlag = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            PackageManager.GET_SIGNING_CERTIFICATES
        } else {
            PackageManager.GET_SIGNATURES
        }
    }
}

private fun AppInfoEntity.toModel(): AppInfo =
    AppInfo(packageName, appName, versionName, installTime, updateTime, requestedPermissions, riskScore, fromUnknownSource, systemApp)
