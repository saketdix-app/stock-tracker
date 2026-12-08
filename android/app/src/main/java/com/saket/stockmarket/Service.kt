package com.saket.stockmarket

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import java.time.DayOfWeek
import java.time.LocalTime
import java.time.ZonedDateTime

/** One engine per day, shared by the service (which runs it) and the screens (which show it). */
object Hub {
    private val flow = MutableStateFlow(Snapshot())
    @Volatile var engine: Engine? = null; private set
    val running get() = engine != null

    fun state(): StateFlow<Snapshot> = flow

    fun start(ctx: Context) {
        if (engine != null) return
        engine = Engine(ctx.applicationContext, flow) { Notify.event(ctx.applicationContext, it) }.also { it.start() }
    }

    fun stop() {
        engine?.stop(); engine = null
    }
}

/** Foreground service: keeps the engine alive while the screen is off, from 09:10 to 15:40 IST on weekdays. */
class MarketService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var watcher: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            Hub.stop(); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return START_NOT_STICKY
        }
        Notify.channels(this)
        val n = Notify.ongoing(this, "Starting…")
        if (Build.VERSION.SDK_INT >= 34) startForeground(Notify.ONGOING_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(Notify.ONGOING_ID, n)
        Hub.start(this)
        Schedule.next(this)
        val startedAt = ZonedDateTime.now(IST)
        watcher?.cancel()
        watcher = scope.launch {
            launch {
                Hub.state().collectLatest { s ->
                    val text = when {
                        s.status != "live" -> s.status
                        else -> "${s.ready} Ready · ${s.zones.count { it.exit.isEmpty() }} holding · " +
                                "candles ${s.candles}/${s.total} · ${s.lastPoll}"
                    }
                    NotificationManagerCompat.from(this@MarketService).notifyIfAllowed(Notify.ONGOING_ID, Notify.ongoing(this@MarketService, text))
                }
            }
            while (true) {
                delay(60_000)
                val now = ZonedDateTime.now(IST)
                val closeAt = now.toLocalDate().atTime(LocalTime.of(15, 40)).atZone(IST)
                val inSession = startedAt.isBefore(closeAt) && startedAt.toLocalTime() >= LocalTime.of(8, 0)
                val done = if (inSession) now.isAfter(closeAt) else now.isAfter(startedAt.plusMinutes(30))
                if (done) {
                    Hub.stop(); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); break
                }
            }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "stop"
        fun start(ctx: Context) = ctx.startForegroundService(Intent(ctx, MarketService::class.java))
        fun stop(ctx: Context) = ctx.startService(Intent(ctx, MarketService::class.java).setAction(ACTION_STOP))
    }
}

fun NotificationManagerCompat.notifyIfAllowed(id: Int, n: Notification) {
    if (areNotificationsEnabled()) runCatching { notify(id, n) }
}

object Notify {
    const val ONGOING_ID = 1
    private const val CH_ALERT = "alerts"
    private const val CH_ONGOING = "engine"

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_ALERT, "Buy / sell zone and exit alerts",
            NotificationManager.IMPORTANCE_HIGH).apply { description = "A stock reached Ready, or a zone stock hit an exit rule" })
        nm.createNotificationChannel(NotificationChannel(CH_ONGOING, "Market watch running",
            NotificationManager.IMPORTANCE_LOW).apply { description = "Shown while the app watches the market" })
    }

    private fun open(ctx: Context) = PendingIntent.getActivity(ctx, 0, Intent(ctx, MainActivity::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun ongoing(ctx: Context, text: String): Notification {
        val stop = PendingIntent.getService(ctx, 1, Intent(ctx, MarketService::class.java).setAction(MarketService.ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(ctx, CH_ONGOING).setSmallIcon(R.drawable.ic_stat)
            .setContentTitle("Watching F&O stocks").setContentText(text).setOngoing(true).setOnlyAlertOnce(true)
            .setContentIntent(open(ctx)).addAction(0, "Stop", stop).build()
    }

    fun tapToStart(ctx: Context) {
        channels(ctx)
        val n = NotificationCompat.Builder(ctx, CH_ALERT).setSmallIcon(R.drawable.ic_stat)
            .setContentTitle("Market opens at 09:15").setContentText("Tap to start watching F&O stocks")
            .setAutoCancel(true).setContentIntent(open(ctx)).build()
        NotificationManagerCompat.from(ctx).notifyIfAllowed(3, n)
    }

    fun event(ctx: Context, e: Event) {
        val st = Settings(ctx)
        val (title, body, id) = when (e) {
            is Event.Ready -> {
                if (!st.notifyReady || (e.t.side == "SHORT" && !st.shorts)) return
                val buy = e.t.side == "LONG"
                Triple("${if (buy) "▲ Buy zone" else "▼ Sell zone"}: ${e.t.symbol} @ %.2f".format(e.t.entry),
                    "Stop %.2f · target %.2f · score %.0f. %s".format(e.t.stop, e.t.target, e.t.score, e.t.why.take(140)),
                    "${e.t.symbol}|${e.t.side}".hashCode())
            }
            is Event.Exit -> {
                if (!st.notifyExit || (e.t.side == "SHORT" && !st.shorts)) return
                Triple("EXIT ${e.t.symbol} (${e.t.exit}) @ %.2f".format(e.t.exitPx ?: e.t.last),
                    "${if (e.t.side == "LONG") "Long" else "Short"} from %.2f · P&L %+.2f%%".format(e.t.entry, e.t.pnl),
                    "${e.t.symbol}|${e.t.side}|exit".hashCode())
            }
        }
        val n = NotificationCompat.Builder(ctx, CH_ALERT).setSmallIcon(R.drawable.ic_stat).setContentTitle(title)
            .setContentText(body).setStyle(NotificationCompat.BigTextStyle().bigText("$body\nSignal only, not a recommendation."))
            .setPriority(NotificationCompat.PRIORITY_HIGH).setAutoCancel(true).setContentIntent(open(ctx)).build()
        NotificationManagerCompat.from(ctx).notifyIfAllowed(id, n)
    }
}

/** Starts the service at 09:10 IST on weekdays (exact alarm, survives Doze), and again after a reboot. */
object Schedule {
    fun next(ctx: Context) {
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 2, Intent(ctx, StartReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)
        if (!Settings(ctx).autoStart) { am.cancel(pi); return }
        var t = ZonedDateTime.now(IST).with(LocalTime.of(9, 10))
        if (!t.isAfter(ZonedDateTime.now(IST))) t = t.plusDays(1)
        while (t.dayOfWeek == DayOfWeek.SATURDAY || t.dayOfWeek == DayOfWeek.SUNDAY) t = t.plusDays(1)
        val ms = t.toInstant().toEpochMilli()
        if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ms, pi)
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ms, pi)
    }

    fun nextText(): String {
        var t = ZonedDateTime.now(IST).with(LocalTime.of(9, 10))
        if (!t.isAfter(ZonedDateTime.now(IST))) t = t.plusDays(1)
        while (t.dayOfWeek == DayOfWeek.SATURDAY || t.dayOfWeek == DayOfWeek.SUNDAY) t = t.plusDays(1)
        return "%s 09:10".format(t.dayOfWeek.name.take(3).lowercase().replaceFirstChar { it.uppercase() })
    }
}

class StartReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED -> Schedule.next(ctx)
            else -> if (Settings(ctx).autoStart) runCatching { MarketService.start(ctx) }.onFailure {
                // Android blocks background starts without the exact-alarm permission: ask with a tap instead
                Schedule.next(ctx); Notify.tapToStart(ctx)
            }
        }
    }
}
