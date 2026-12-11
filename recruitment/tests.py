from datetime import date, time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.signing import dumps
from django.test import TestCase, override_settings
from django.urls import reverse

from tracker.models import Enquiry, Family, Subject

from .models import JobAd, TutorApplication
from .services import format_job_ad_message


class TutorRecruitmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="recruiter",
            password="recruiter-password",
            is_staff=True,
        )
        cls.english = Subject.objects.get(name="English")
        cls.maths = Subject.objects.get(name="Maths")

    def setUp(self):
        family = Family.objects.create(
            parent_name="Example Parent",
            parent_phone="+2348012345678",
            parent_email="parent@example.test",
            country="Nigeria",
        )
        self.enquiry = Enquiry.objects.create(
            family=family,
            child_name="Private Student Name",
            school_year="Year 5",
            preferred_assessment_date=date(2027, 2, 10),
            preferred_assessment_time=time(16, 30),
        )
        self.enquiry.subjects.set((self.english, self.maths))
        self.job_ad = JobAd.objects.create(
            enquiry=self.enquiry,
            status="sent",
        )
        self.application = TutorApplication.objects.create(
            job_ad=self.job_ad,
            subject=self.english,
            full_name="Applicant Tutor",
            email="tutor@example.test",
            whatsapp_number="+2348098765432",
            years_of_experience=4,
            demo_video="https://example.test/demo",
            cv="",
        )
        self.client.force_login(self.user)

    @override_settings(TUTOR_HOURLY_RATE_NGN=5000)
    def test_job_ad_shows_per_subject_schedule_and_monthly_estimate_anonymously(self):
        self.enquiry.class_schedule = {
            str(self.english.pk): {"sat": "16:00", "tue": "16:00"},
            str(self.maths.pk): {"mon": "17:00", "wed": "16:00", "thu": "17:00"},
        }
        self.enquiry.save(update_fields=("class_schedule",))

        message = format_job_ad_message(self.job_ad)

        self.assertIn("Online Tutor Opportunity - Nigeria", message)
        self.assertIn("Subjects: English, Maths", message)
        self.assertIn("English Lessons: 2 day(s) per week", message)
        self.assertIn("English Schedule: Tue: 16:00, Sat: 16:00", message)
        self.assertIn("English Earning: ₦40,000 per month", message)
        self.assertIn("Maths Lessons: 3 day(s) per week", message)
        self.assertIn("Maths Earning: ₦60,000 per month", message)
        self.assertNotIn(self.enquiry.child_name, message)
        self.assertNotIn("5000", message)
        self.assertNotIn("Student:", message)

    def test_public_tutor_application_page_does_not_reveal_student_name(self):
        token = dumps(
            {"job_ad_id": self.job_ad.pk},
            salt="tutor-application-salt",
        )

        response = self.client.get(
            reverse("recruitment:tutor_apply", kwargs={"token": token})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.job_ad.ref_code)
        self.assertNotContains(response, self.enquiry.child_name)
        self.assertNotContains(response, "Student:")

    @override_settings(
        DEFAULT_FROM_EMAIL="recruitment@example.test",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_reject_tutor_emails_application_reason_and_records_rejection(self):
        response = self.client.post(
            reverse("recruitment:reject_tutor", args=[self.application.pk])
        )

        self.assertRedirects(response, reverse("recruitment:ads_responded"))
        self.application.refresh_from_db()
        self.assertTrue(self.application.is_rejected)
        self.assertIsNotNone(self.application.rejected_at)
        self.assertFalse(self.application.is_approved)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("high volume of applications", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, [self.application.email])

    @override_settings(
        DEFAULT_FROM_EMAIL="recruitment@example.test",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    @patch("recruitment.services.send_mail", return_value=0)
    def test_rejection_email_failure_keeps_application_pending(self, send_mail_mock):
        response = self.client.post(
            reverse("recruitment:reject_tutor", args=[self.application.pk])
        )

        self.assertRedirects(response, reverse("recruitment:ads_responded"))
        self.application.refresh_from_db()
        self.assertFalse(self.application.is_rejected)
        self.assertIsNone(self.application.rejected_at)
        self.assertTrue(send_mail_mock.called)

    @patch("recruitment.views.send_approval_notifications", return_value={})
    @patch(
        "recruitment.views.get_or_create_student_meeting",
        return_value=type("Meeting", (), {"meet_url": "https://meet.example.test/room"})(),
    )
    def test_approval_uses_parent_preferred_assessment_date_and_time(
        self,
        meeting_mock,
        notifications_mock,
    ):
        response = self.client.post(
            reverse("recruitment:approve_tutor", args=[self.application.pk]),
            {"assessment_date": "", "assessment_time": ""},
        )

        self.assertRedirects(response, reverse("recruitment:ads_responded"))
        self.application.refresh_from_db()
        self.enquiry.refresh_from_db()
        self.assertTrue(self.application.is_approved)
        self.assertEqual(self.application.assessment_date, date(2027, 2, 10))
        self.assertEqual(self.application.assessment_time, time(16, 30))
        self.assertEqual(self.enquiry.assessment_date, date(2027, 2, 10))
        self.assertEqual(self.enquiry.assessment_time, time(16, 30))
        meeting_mock.assert_called_once_with(self.enquiry)
        notifications_mock.assert_called_once_with(self.application)
