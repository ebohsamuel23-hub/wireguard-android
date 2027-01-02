/*
 * NEXUS profile management.
 * Contact details are submitted to the NEXUS backend for administrator approval.
 */
package com.wireguard.android.activity

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.text.InputType
import android.util.Patterns
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import androidx.appcompat.app.AppCompatActivity

class NexusProfileActivity : AppCompatActivity() {
    private lateinit var phoneInput: EditText
    private lateinit var emailInput: EditText
    private lateinit var purchaseNotifications: CheckBox
    private lateinit var activationNotifications: CheckBox
    private lateinit var expiryNotifications: CheckBox
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        title = "Mon profil"
        buildScreen()
    }

    private fun buildScreen() {
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        val notifications = getSharedPreferences(NOTIFICATION_PREFS, MODE_PRIVATE)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(20), dp(22), dp(28))
            setBackgroundColor(Color.rgb(10, 18, 34))
        }
        content.addView(TextView(this).apply {
            text = "Mon profil NEXUS"
            textSize = 26f
            setTextColor(Color.WHITE)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        }, matchWidth())
        content.addView(TextView(this).apply {
            text = "Tes coordonnées et tes préférences de compte."
            textSize = 14f
            setTextColor(Color.rgb(184, 199, 221))
        }, withTopMargin(6))

        content.addView(sectionTitle("INFORMATIONS PERSONNELLES"), withTopMargin(24))
        phoneInput = EditText(this).apply {
            hint = "Numéro au format international (+...)"
            inputType = InputType.TYPE_CLASS_PHONE
            setSingleLine(true)
            setText(prefs.getString(KEY_PHONE, ""))
            setTextColor(Color.WHITE)
            setHintTextColor(Color.rgb(150, 166, 190))
            setBackgroundColor(Color.rgb(27, 40, 62))
            setPadding(dp(12), dp(12), dp(12), dp(12))
        }
        content.addView(phoneInput, withTopMargin(8))
        emailInput = EditText(this).apply {
            hint = "Adresse e-mail"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            setSingleLine(true)
            setText(prefs.getString(KEY_EMAIL, ""))
            setTextColor(Color.WHITE)
            setHintTextColor(Color.rgb(150, 166, 190))
            setBackgroundColor(Color.rgb(27, 40, 62))
            setPadding(dp(12), dp(12), dp(12), dp(12))
        }
        content.addView(emailInput, withTopMargin(10))

        content.addView(sectionTitle("NOTIFICATIONS"), withTopMargin(26))
        content.addView(TextView(this).apply {
            text = "Choisis les alertes que tu souhaites recevoir dans NEXUS."
            textSize = 13f
            setTextColor(Color.rgb(184, 199, 221))
        }, withTopMargin(5))
        purchaseNotifications = notificationCheck("Achats et paiements", notifications.getBoolean(KEY_NOTIFY_PURCHASE, true))
        activationNotifications = notificationCheck("Activation des forfaits", notifications.getBoolean(KEY_NOTIFY_ACTIVATION, true))
        expiryNotifications = notificationCheck("Expiration et fin de forfait", notifications.getBoolean(KEY_NOTIFY_EXPIRY, true))
        content.addView(purchaseNotifications, withTopMargin(8))
        content.addView(activationNotifications, withTopMargin(2))
        content.addView(expiryNotifications, withTopMargin(2))

        status = TextView(this).apply {
            textSize = 13f
            setTextColor(Color.rgb(255, 190, 110))
        }
        content.addView(status, withTopMargin(12))
        content.addView(Button(this).apply {
            text = "Enregistrer les modifications"
            setOnClickListener { saveProfile() }
        }, withTopMargin(14))

        content.addView(TextView(this).apply {
            text = "Tes coordonnées sont transmises au backend NEXUS pour validation par l’administrateur. Aucun SMS ni e-mail automatique n’est envoyé."
            textSize = 12f
            setTextColor(Color.rgb(150, 166, 190))
        }, withTopMargin(18))

        setContentView(ScrollView(this).apply { addView(content) })
    }

    private fun saveProfile() {
        val phone = phoneInput.text.toString().trim().replace(Regex("[\\s().-]"), "")
        val email = emailInput.text.toString().trim()
        if (!PHONE_PATTERN.matches(phone)) {
            status.text = "Entre un numéro valide avec son indicatif international."
            return
        }
        if (!Patterns.EMAIL_ADDRESS.matcher(email).matches()) {
            status.text = "Entre une adresse e-mail valide."
            return
        }
        val api = getSharedPreferences(NOTIFICATION_PREFS_CONNECTION, MODE_PRIVATE)
            .getString(KEY_API_URL, "").orEmpty().trim().trimEnd('/')
        if (!api.startsWith("https://")) {
            status.text = "Configure d’abord l’adresse HTTPS du backend dans le centre de notifications."
            return
        }
        status.text = "Enregistrement du profil auprès du serveur…"
        Thread {
            var message = "Impossible d’enregistrer la demande."
            var saved = false
            try {
                val payload = JSONObject().apply {
                    put("phone_number", phone)
                    put("email", email)
                }
                val connection = (URL("$api/client-requests").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 15000
                    readTimeout = 15000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                    setRequestProperty("Accept", "application/json")
                    outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
                }
                val code = connection.responseCode
                val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                    ?.bufferedReader()?.use { it.readText() }.orEmpty()
                connection.disconnect()
                if (code !in 200..299) {
                    val detail = runCatching { JSONObject(body).optString("detail") }.getOrNull().orEmpty()
                    throw IllegalStateException(detail.ifBlank { "Erreur serveur HTTP $code." })
                }
                val response = JSONObject(body)
                val requestId = response.optLong("request_id", 0L)
                if (!response.optBoolean("success") || requestId <= 0L) {
                    throw IllegalStateException("Réponse du serveur invalide.")
                }
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putString(KEY_PHONE, phone)
                    .putString(KEY_EMAIL, email)
                    .putLong(KEY_REQUEST_ID, requestId)
                    .putString(KEY_REQUEST_STATUS, response.optString("status", "pending"))
                    .apply()
                getSharedPreferences(NOTIFICATION_PREFS, MODE_PRIVATE).edit()
                    .putBoolean(KEY_NOTIFY_PURCHASE, purchaseNotifications.isChecked)
                    .putBoolean(KEY_NOTIFY_ACTIVATION, activationNotifications.isChecked)
                    .putBoolean(KEY_NOTIFY_EXPIRY, expiryNotifications.isChecked)
                    .apply()
                message = "Demande enregistrée (n° $requestId). Validation nécessaire dans NEXUS ADMIN. Aucun SMS ni e-mail envoyé."
                saved = true
            } catch (error: Exception) {
                message = "Synchronisation impossible : ${error.message ?: "erreur réseau"}"
            }
            val finalMessage = message
            val finalSaved = saved
            runOnUiThread {
                status.text = finalMessage
                if (finalSaved) {
                    if (intent.getBooleanExtra(EXTRA_EDIT_MODE, false)) {
                        Toast.makeText(this, "Demande de profil enregistrée.", Toast.LENGTH_LONG).show()
                        finish()
                    } else {
                        startActivity(Intent(this, MainActivity::class.java))
                        finish()
                    }
                }
            }
        }.start()
    }
    private fun sectionTitle(value: String) = TextView(this).apply {
        text = value
        textSize = 12f
        letterSpacing = 0.08f
        setTextColor(Color.rgb(142, 92, 247))
        setTypeface(typeface, android.graphics.Typeface.BOLD)
    }

    private fun notificationCheck(label: String, checked: Boolean) = CheckBox(this).apply {
        text = label
        isChecked = checked
        textSize = 14f
        setTextColor(Color.WHITE)
        buttonTintList = android.content.res.ColorStateList.valueOf(Color.rgb(63, 169, 245))
        setPadding(0, dp(5), 0, dp(5))
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun matchWidth() = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
    )
    private fun withTopMargin(top: Int) = matchWidth().apply { topMargin = dp(top) }

    companion object {
        const val PREFS = "nexus_profile"
        const val KEY_PHONE = "phone"
        const val KEY_EMAIL = "email"
        const val NOTIFICATION_PREFS = "nexus_notification_preferences"
        private const val NOTIFICATION_PREFS_CONNECTION = "nexus_notification_connection"
        private const val KEY_API_URL = "api_url"
        private const val KEY_REQUEST_ID = "client_request_id"
        private const val KEY_REQUEST_STATUS = "client_request_status"
        const val KEY_NOTIFY_PURCHASE = "notify_purchase"
        const val KEY_NOTIFY_ACTIVATION = "notify_activation"
        const val KEY_NOTIFY_EXPIRY = "notify_expiry"
        const val EXTRA_EDIT_MODE = "edit_profile"
        private val PHONE_PATTERN = Regex("^\\+[1-9][0-9]{7,14}$")
    }
}
