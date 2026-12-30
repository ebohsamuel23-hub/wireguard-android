/*
 * NEXUS phone-number authentication using Firebase Phone Auth.
 * SMS delivery requires a configured Firebase Android app and Phone provider.
 */
package com.wireguard.android.activity

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseException
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.PhoneAuthCredential
import com.google.firebase.auth.PhoneAuthOptions
import com.google.firebase.auth.PhoneAuthProvider
import java.util.concurrent.TimeUnit

class NexusPhoneAuthActivity : AppCompatActivity() {
    private lateinit var auth: FirebaseAuth
    private lateinit var phoneInput: EditText
    private lateinit var codeInput: EditText
    private lateinit var status: TextView
    private lateinit var sendButton: Button
    private lateinit var verifyButton: Button
    private var verificationId: String? = null
    private var resendToken: PhoneAuthProvider.ForceResendingToken? = null
    private var requestedPhone: String? = null
    private val mainHandler = Handler(Looper.getMainLooper())
    private var resendAvailableAt = 0L
    private val resendTicker = object : Runnable {
        override fun run() {
            val remaining = (resendAvailableAt - System.currentTimeMillis() + 999L) / 1000L
            if (remaining <= 0L) {
                sendButton.isEnabled = true
                sendButton.text = "Renvoyer le code SMS"
            } else {
                sendButton.isEnabled = false
                sendButton.text = "Renvoyer dans " + (remaining / 60) + ":" +
                    (remaining % 60).toString().padStart(2, '0')
                mainHandler.postDelayed(this, 1000L)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (FirebaseApp.initializeApp(this) == null) {
            showConfigurationError()
            return
        }
        auth = FirebaseAuth.getInstance()
        buildScreen()
    }

    private fun buildScreen() {
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(24), dp(24), dp(24), dp(24))
        }
        content.addView(TextView(this).apply {
            text = "Connexion NEXUS"
            textSize = 26f
        }, matchWidth())
        content.addView(TextView(this).apply {
            text = "Entre ton numéro au format international. Nous t’enverrons un code par SMS."
            textSize = 15f
        }, withTopMargin())
        phoneInput = EditText(this).apply {
            hint = "+12345678900"
            inputType = InputType.TYPE_CLASS_PHONE
            setSingleLine(true)
        }
        content.addView(phoneInput, withTopMargin())
        sendButton = Button(this).apply {
            text = "Envoyer le code SMS"
            setOnClickListener { requestCode(resendToken) }
        }
        content.addView(sendButton, withTopMargin())
        codeInput = EditText(this).apply {
            hint = "Code reçu par SMS"
            inputType = InputType.TYPE_CLASS_NUMBER
            setSingleLine(true)
            visibility = View.GONE
        }
        content.addView(codeInput, withTopMargin())
        verifyButton = Button(this).apply {
            text = "Vérifier le code"
            visibility = View.GONE
            setOnClickListener { verifyCode() }
        }
        content.addView(verifyButton, withTopMargin())
        status = TextView(this).apply { textSize = 14f }
        content.addView(status, withTopMargin())
        setContentView(content)
    }

    private fun requestCode(token: PhoneAuthProvider.ForceResendingToken? = null) {
        val phone = phoneInput.text.toString().trim()
        if (!PHONE_PATTERN.matches(phone)) {
            status.text = "Numéro invalide. Utilise le format international, par exemple +12345678900."
            return
        }
        if (requestedPhone != null && requestedPhone != phone) {
            verificationId = null
            resendToken = null
            codeInput.visibility = View.GONE
            verifyButton.visibility = View.GONE
            codeInput.text.clear()
            mainHandler.removeCallbacks(resendTicker)
            resendAvailableAt = 0L
        }
        val effectiveToken = if (requestedPhone == phone) token else null
        if (effectiveToken != null && resendAvailableAt > System.currentTimeMillis()) return
        sendButton.isEnabled = false
        status.text = "Demande d’envoi du SMS…"
        val callbacks = object : PhoneAuthProvider.OnVerificationStateChangedCallbacks() {
            override fun onVerificationCompleted(credential: PhoneAuthCredential) {
                signIn(credential)
            }

            override fun onVerificationFailed(exception: FirebaseException) {
                sendButton.isEnabled = true
                sendButton.text = if (verificationId == null) "Envoyer le code SMS" else "Renvoyer le code SMS"
                status.text = "Impossible d’envoyer le SMS : " +
                    (exception.localizedMessage ?: "erreur Firebase")
            }

            override fun onCodeSent(
                id: String,
                token: PhoneAuthProvider.ForceResendingToken
            ) {
                verificationId = id
                requestedPhone = phone
                resendToken = token
                codeInput.visibility = View.VISIBLE
                verifyButton.visibility = View.VISIBLE
                resendAvailableAt = System.currentTimeMillis() + RESEND_DELAY_MS
                mainHandler.removeCallbacks(resendTicker)
                mainHandler.post(resendTicker)
                status.text = "Code envoyé. Tu pourras en demander un nouveau dans 2 minutes."
            }
        }
        val options = PhoneAuthOptions.newBuilder(auth)
            .setPhoneNumber(phone)
            .setTimeout(60L, TimeUnit.SECONDS)
            .setActivity(this)
            .setCallbacks(callbacks)
            .build()
        if (effectiveToken != null) {
            PhoneAuthProvider.verifyPhoneNumber(options, effectiveToken)
        } else {
            PhoneAuthProvider.verifyPhoneNumber(options)
        }
    }

    private fun verifyCode() {
        val id = verificationId
        val code = codeInput.text.toString().trim()
        if (id.isNullOrBlank() || code.length !in 4..8) {
            status.text = "Entre le code reçu par SMS."
            return
        }
        verifyButton.isEnabled = false
        signIn(PhoneAuthProvider.getCredential(id, code))
    }

    private fun signIn(credential: PhoneAuthCredential) {
        auth.signInWithCredential(credential).addOnCompleteListener(this) { task ->
            verifyButton.isEnabled = true
            sendButton.isEnabled = true
            if (task.isSuccessful && auth.currentUser != null) {
                status.text = "Numéro vérifié avec succès."
                setResult(RESULT_OK)
                finish()
                startActivity(android.content.Intent(this, MainActivity::class.java))
            } else {
                status.text = "Vérification échouée : " +
                    (task.exception?.localizedMessage ?: "réessaie")
            }
        }
    }

    override fun onDestroy() {
        mainHandler.removeCallbacks(resendTicker)
        super.onDestroy()
    }

    private fun showConfigurationError() {
        setContentView(TextView(this).apply {
            text = "La configuration Firebase de NEXUS est manquante. L’authentification SMS n’est pas encore activée."
            textSize = 17f
            setPadding(dp(24), dp(24), dp(24), dp(24))
        })
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    private fun matchWidth() = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT,
        LinearLayout.LayoutParams.WRAP_CONTENT
    )

    private fun withTopMargin(): LinearLayout.LayoutParams =
        matchWidth().apply { topMargin = dp(14) }

    companion object {
        private const val RESEND_DELAY_MS = 120_000L
        private val PHONE_PATTERN = Regex("^\\+[1-9][0-9]{7,14}$")
    }
}
