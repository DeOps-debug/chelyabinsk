package ru.chelyabinsk.jobs

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray

data class Vacancy(val title:String,val employer:String,val salary:String,val schedule:String,val url:String,val phone:String)

class MainActivity : ComponentActivity() {
    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        FirebaseApp.initializeApp(this)?.let { app ->
            FirebaseMessaging.getInstance(app).subscribeToTopic("chelyabinsk-jobs")
        }
        setContent { JobsScreen() }
    }
}

@Composable
fun JobsScreen() {
    val context = LocalContext.current
    var jobs by remember { mutableStateOf<List<Vacancy>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var refreshKey by remember { mutableIntStateOf(0) }

    LaunchedEffect(refreshKey) {
        loading = true
        error = ""
        try {
            jobs = withContext(Dispatchers.IO) {
                val url = "https://raw.githubusercontent.com/DeOps-debug/chelyabinsk/main/jobs.json"
                val request = Request.Builder().url(url).build()
                val body = OkHttpClient().newCall(request).execute().use { it.body?.string() ?: "[]" }
                val array = JSONArray(body)
                (0 until array.length()).map { i ->
                    val o = array.getJSONObject(i)
                    Vacancy(o.optString("title"), o.optString("employer"), o.optString("salary"),
                        o.optString("schedule"), o.optString("url"), o.optString("phone"))
                }
            }
        } catch (e: Exception) {
            error = "Не удалось загрузить список. Проверь интернет и попробуй ещё раз."
        }
        loading = false
    }

    MaterialTheme {
        Column(Modifier.fillMaxSize().padding(16.dp)) {
            Text("Работа Челябинск", style = MaterialTheme.typography.headlineMedium)
            Text("Автоматический поиск вакансий • ежедневная оплата")
            Spacer(Modifier.height(12.dp))
            Button(onClick = { refreshKey++ }, enabled = !loading) { Text("Обновить список") }
            if (loading) CircularProgressIndicator(Modifier.padding(8.dp))
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            Text("Найдено: ${jobs.size}", modifier = Modifier.padding(vertical = 8.dp))
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(jobs) { v ->
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp)) {
                            Text(v.title, style = MaterialTheme.typography.titleMedium)
                            Text(v.employer)
                            Text(v.salary)
                            Text(v.schedule)
                            if (v.phone.isNotBlank()) Text("Телефон: ${v.phone}")
                            Text("Открыть вакансию", color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.clickable {
                                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(v.url)))
                                }.padding(top = 8.dp))
                        }
                    }
                }
            }
        }
    }
}
