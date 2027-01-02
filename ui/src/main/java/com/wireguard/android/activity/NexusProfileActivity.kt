/*
 * NEXUS profile management.
 * Contact details and notification preferences are stored locally on this device.
 * No SMS or email verification is performed by this screen.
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
            text = "Les coordonnées sont enregistrées sur cet appareil. Leur vérification par SMS ou e-mail n'est pas encore activée."
            textSize = 12f
            setTextColor(Color.rgb(150, 166, 190))
        }, withTopMargin(18))

        setContentView(ScrollView(this).apply { addView(content) })
    }

    private fun saveProfile() {
        val phone = phoneInput.text.toString().trim()
        val email = emailInput.text.toString().trim()
        if (!PHONE_PATTERN.matches(phone)) {
            status.text = "Entre un numéro valide avec son indicatif international, par exemple +237..."
            return
        }
        if (!Patterns.EMAIL_ADDRESS.matcher(email).matches()) {
            status.text = "Entre une adresse e-mail valide."
            return
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .putString(KEY_PHONE, phone)
            .putString(KEY_EMAIL, email)
            .apply()
        getSharedPreferences(NOTIFICATION_PREFS, MODE_PRIVATE).edit()
            .putBoolean(KEY_NOTIFY_PURCHASE, purchaseNotifications.isChecked)
            .putBoolean(KEY_NOTIFY_ACTIVATION, activationNotifications.isChecked)
            .putBoolean(KEY_NOTIFY_EXPIRY, expiryNotifications.isChecked)
            .apply()

        if (intent.getBooleanExtra(EXTRA_EDIT_MODE, false)) {
            Toast.makeText(this, "Profil enregistré.", Toast.LENGTH_SHORT).show()
            finish()
        } else {
            startActivity(Intent(this, MainActivity::class.java))
            finish()
        }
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
        const val KEY_NOTIFY_PURCHASE = "notify_purchase"
        const val KEY_NOTIFY_ACTIVATION = "notify_activation"
        const val KEY_NOTIFY_EXPIRY = "notify_expiry"
        const val EXTRA_EDIT_MODE = "edit_profile"
        private val PHONE_PATTERN = Regex("^\\+[1-9][0-9]{7,14}$")
    }
}
