package ru.chelyabinsk.jobs

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

class JobsMessagingService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        val channel="new_jobs"
        val manager=getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if(Build.VERSION.SDK_INT>=26) manager.createNotificationChannel(NotificationChannel(channel,"Новые вакансии",NotificationManager.IMPORTANCE_HIGH))
        val intent=Intent(this,MainActivity::class.java)
        val pending=PendingIntent.getActivity(this,0,intent,PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val notification=NotificationCompat.Builder(this,channel)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(message.notification?.title ?: "Новая подходящая вакансия")
            .setContentText(message.notification?.body ?: "Появилось новое объявление в Челябинске")
            .setAutoCancel(true).setContentIntent(pending).build()
        manager.notify((System.currentTimeMillis()%100000).toInt(),notification)
    }
}
