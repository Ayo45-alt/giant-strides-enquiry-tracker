from datetime import datetime, time

from django import forms
from django.utils import timezone
from django.forms import formset_factory

from .country_data import (
    COUNTRY_CHOICES,
    COUNTRY_TIME_ZONE_CHOICES,
    COUNTRY_TIME_ZONES,
    TIME_ZONE_LABELS,
)
from .models import Subject


DAYS = [
    ("mon", "Mon"),
    ("tue", "Tue"),
    ("wed", "Wed"),
    ("thu", "Thu"),
    ("fri", "Fri"),
    ("sat", "Sat"),
    ("sun", "Sun"),
]


def _time_label(value):
    return datetime.combine(datetime.today(), value).strftime("%I:%M %p").lstrip("0")


TIME_CHOICES = [("", "Select time")] + [
    (f"{hour:02d}:{minute:02d}", _time_label(time(hour, minute)))
    for hour in range(6, 22)
    for minute in (0, 30)
    if not (hour == 21 and minute == 30)
]
TIME_LABELS = dict(TIME_CHOICES)


class ParentEnquiryForm(forms.Form):
    parent_name = forms.CharField(
        max_length=150,
        label="Your full name (parent or guardian)",
        widget=forms.TextInput(attrs={"placeholder": "Enter your full name"}),
    )
    parent_phone = forms.CharField(
        max_length=30,
        label="Your phone number (WhatsApp)",
        widget=forms.TextInput(attrs={"placeholder": "With country code, e.g. +234"}),
    )
    parent_email = forms.EmailField(
        required=False,
        max_length=254,
        label="Your email address",
        widget=forms.EmailInput(attrs={"placeholder": "name@example.com"}),
    )
    location = forms.ChoiceField(
        choices=(("", "Select your country"),)
        + tuple((name, name) for _code, name in COUNTRY_CHOICES),
        label="Country",
        widget=forms.Select(attrs={"autocomplete": "country-name"}),
    )
    time_zone = forms.ChoiceField(
        choices=(("", "Select a country first"),),
        label="Your time zone (for class times)",
        help_text="Choose your country to set your local time zone. If your country has multiple zones, you can select the one for your area.",
    )
    child_count = forms.ChoiceField(
        choices=[(str(count), str(count)) for count in range(1, 6)],
        initial="1",
        label="Number of children",
        widget=forms.Select(attrs={"class": "form-input child-count-select"}),
    )
    website = forms.CharField(
        required=False,
        label="",
        widget=forms.TextInput(
            attrs={
                "class": "honeypot",
                "tabindex": "-1",
                "autocomplete": "off",
                "aria-hidden": "true",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        country_name = ""
        if self.is_bound:
            country_name = self.data.get(self.add_prefix("location"), "")
        else:
            country_name = self.initial.get("location", "")
        zone_choices = COUNTRY_TIME_ZONE_CHOICES.get(country_name, ())
        self.fields["time_zone"].choices = (
            (("", "Select a time zone"),) + zone_choices
            if zone_choices
            else (("", "Select a country first"),)
        )
        if zone_choices and not self.is_bound and not self.initial.get("time_zone"):
            self.initial["time_zone"] = COUNTRY_TIME_ZONES[country_name][0]
        for name, field in self.fields.items():
            if name not in {"child_count", "website"}:
                field.widget.attrs["class"] = "form-input"


class ChildEnquiryForm(forms.Form):
    child_name = forms.CharField(
        max_length=150,
        label="Child's full name",
        widget=forms.TextInput(attrs={"placeholder": "First and last name"}),
    )
    school_year = forms.CharField(
        max_length=50,
        label="Child's current school year",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Year 5"}),
    )
    preferred_assessment_date = forms.DateField(
        required=False,
        label="Pick a date for the assessment",
        help_text="Our team will confirm the exact time with you.",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    preferred_assessment_time = forms.TimeField(
        required=False,
        label="Preferred assessment time",
        help_text="Optional; your local time zone is used.",
        widget=forms.TimeInput(attrs={"type": "time"}),
    )
    subjects = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.filter(is_active=True),
        required=True,
        label="Subjects your child needs help with",
        error_messages={"required": "Please choose at least one subject."},
        widget=forms.CheckboxSelectMultiple,
    )

    field_order = [
        "child_name",
        "school_year",
        "subjects",
        "preferred_assessment_date",
        "preferred_assessment_time",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._schedule_field_names = set()
        schedule_configs = []
        for subject in Subject.objects.filter(is_active=True).order_by(
            "sort_order",
            "name",
        ):
            day_field_name = f"schedule_{subject.pk}_days"
            self.fields[day_field_name] = forms.MultipleChoiceField(
                required=False,
                choices=DAYS,
                label=f"{subject.name} days",
                widget=forms.CheckboxSelectMultiple,
            )
            self._schedule_field_names.add(day_field_name)
            time_fields = []
            for day_key, day_label in DAYS:
                time_field_name = f"schedule_{subject.pk}_{day_key}"
                self.fields[time_field_name] = forms.ChoiceField(
                    required=False,
                    choices=TIME_CHOICES,
                    label=day_label,
                    widget=forms.Select(attrs={"class": "form-input schedule-time"}),
                )
                time_fields.append(
                    {
                        "key": day_key,
                        "label": day_label,
                        "name": time_field_name,
                    }
                )
                self._schedule_field_names.add(time_field_name)
            schedule_configs.append(
                {
                    "subject": subject,
                    "days_field_name": day_field_name,
                    "time_fields": time_fields,
                }
            )

        self.subject_schedule_groups = []
        for config in schedule_configs:
            day_field = self[config["days_field_name"]]
            time_fields = [
                {
                    **time_field,
                    "field": self[time_field["name"]],
                }
                for time_field in config["time_fields"]
            ]
            self.subject_schedule_groups.append(
                {
                    "subject": config["subject"],
                    "days_field": day_field,
                    "time_fields": time_fields,
                    "day_rows": [
                        {
                            "checkbox": checkbox,
                            "time_field": time_field["field"],
                            "key": time_field["key"],
                            "label": time_field["label"],
                        }
                        for checkbox, time_field in zip(day_field, time_fields)
                    ],
                }
            )

        for name, field in self.fields.items():
            if name not in {"subjects"} | self._schedule_field_names:
                field.widget.attrs["class"] = "form-input"
        self.fields["preferred_assessment_date"].widget.attrs["min"] = (
            timezone.localdate().isoformat()
        )
        self.fields["preferred_assessment_time"].widget.attrs["step"] = "1800"

    def clean_preferred_assessment_date(self):
        value = self.cleaned_data.get("preferred_assessment_date")
        if value and value < timezone.localdate():
            raise forms.ValidationError("Please pick a date that is not in the past.")
        return value

    def clean(self):
        cleaned = super().clean()
        selected_subjects = cleaned.get("subjects") or []
        schedule = {}
        for subject in selected_subjects:
            day_field_name = f"schedule_{subject.pk}_days"
            selected_days = cleaned.get(day_field_name) or []
            subject_schedule = {}
            for day_key, _day_label in DAYS:
                if day_key not in selected_days:
                    continue
                time_field_name = f"schedule_{subject.pk}_{day_key}"
                selected_time = cleaned.get(time_field_name)
                if not selected_time:
                    self.add_error(
                        time_field_name,
                        "Choose a lesson time for this day.",
                    )
                else:
                    subject_schedule[day_key] = selected_time
            if subject_schedule:
                schedule[str(subject.pk)] = subject_schedule

        assessment_date = cleaned.get("preferred_assessment_date")
        assessment_time = cleaned.get("preferred_assessment_time")
        if assessment_date and not assessment_time:
            self.add_error(
                "preferred_assessment_time",
                "Choose a preferred assessment time for the selected date.",
            )
        elif assessment_time and not assessment_date:
            self.add_error(
                "preferred_assessment_date",
                "Choose a preferred assessment date for the selected time.",
            )

        cleaned["class_schedule"] = schedule
        return cleaned

def schedule_summary(schedule, time_zone="", subjects=()):
    if not schedule:
        return ""
    day_labels = dict(DAYS)
    if subjects:
        subject_schedules = []
        for subject in subjects:
            days = schedule.get(str(subject.pk), {})
            if not isinstance(days, dict) or not days:
                continue
            day_values = [
                f"{day_labels[key]} {TIME_LABELS.get(days[key], days[key])}"
                for key, _label in DAYS
                if key in days
            ]
            if day_values:
                subject_schedules.append(
                    f"{subject.name}: {', '.join(day_values)}"
                )
        text = "; ".join(subject_schedules)
    else:
        days = [day_labels[key] for key, _label in DAYS if key in schedule]
        value = next(iter(schedule.values()))
        text = f"{', '.join(days)} at {TIME_LABELS.get(value, value)}"
    zone = TIME_ZONE_LABELS.get(time_zone, time_zone)
    return f"{text} ({zone})" if zone else text


ChildEnquiryFormSet = formset_factory(
    ChildEnquiryForm,
    extra=5,
    max_num=5,
    validate_max=True,
)


def child_formset_data(post_data, selected_count, prefix="children"):
    data = post_data.copy()
    data[f"{prefix}-TOTAL_FORMS"] = str(selected_count)
    data[f"{prefix}-INITIAL_FORMS"] = "0"

    for index in range(selected_count, 5):
        for field_name in ChildEnquiryForm.base_fields:
            data.pop(f"{prefix}-{index}-{field_name}", None)

    return data
