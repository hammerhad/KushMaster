from django.db import models


class ChatMessage(models.Model):
    """Store chat history for Gemini game assistant."""

    session_key = models.CharField(max_length=64, db_index=True)
    fixture_id = models.PositiveBigIntegerField(db_index=True)
    role = models.CharField(max_length=10, choices=[("user", "User"), ("assistant", "Assistant")])
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"[{self.role}] fixture={self.fixture_id}: {self.content[:50]}"
