"""Clubs: profile visibility and shared leadership (Delivery 6)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from landing.models import UserProfile
from notifications.services import counts_for

from .models import Club, ClubMembership, ClubMessage


def student(username, first):
    user = get_user_model().objects.create_user(
        username=f"{username}@bc.edu", email=f"{username}@bc.edu", first_name=first, last_name="Eagle",
    )
    UserProfile.objects.create(user=user, google_id=username, class_year="2027", major="Biology")
    return user


class ClubSetup(TestCase):
    def setUp(self):
        self.leader = student("leader", "Lena")
        self.member = student("member", "Milo")
        self.outsider = student("outsider", "Omar")
        self.club = Club.objects.create(
            name="Outing Club", category="sports", description="Hikes", creator=self.leader,
        )
        self.leader_membership = ClubMembership.objects.create(user=self.leader, club=self.club, role="admin")
        self.member_membership = ClubMembership.objects.create(user=self.member, club=self.club)
        self.detail = reverse("clubs_detail", args=[self.club.id])

    def role(self, user):
        return ClubMembership.objects.get(user=user, club=self.club).role


class ProfileVisibilityTests(ClubSetup):
    def test_joining_on_the_clubs_page_shows_the_club_on_your_profile(self):
        self.client.force_login(self.outsider)
        self.client.post(reverse("clubs_join", args=[self.club.id]))
        page = self.client.get(reverse("profile"))
        self.assertIn(self.club.id, page.context["joined_sport_ids"])
        self.assertNotIn(self.club.id, page.context["hidden_group_ids"])

    def test_hide_and_show_from_the_club_page(self):
        self.client.force_login(self.member)
        url = reverse("clubs_profile_visibility", args=[self.club.id])
        self.assertRedirects(self.client.post(url, {"show": "0"}), self.detail)
        self.assertFalse(ClubMembership.objects.get(user=self.member).show_on_profile)
        self.assertIn(self.club.id, self.client.get(reverse("profile")).context["hidden_group_ids"])
        self.client.post(url, {"show": "1"})
        self.assertTrue(ClubMembership.objects.get(user=self.member).show_on_profile)

    def test_hiding_does_not_leave_the_club(self):
        self.client.force_login(self.member)
        self.client.post(reverse("clubs_profile_visibility", args=[self.club.id]), {"show": "0"})
        self.assertTrue(ClubMembership.objects.filter(user=self.member, club=self.club).exists())

    def test_profile_save_updates_visibility(self):
        self.client.force_login(self.member)
        ids = str(self.club.id)
        self.client.post(reverse("profile"), {
            "class_year": "2027", "major": "Biology",
            "clubs": "", "sports": ids, "original_memberships": ids, "hidden_groups": ids,
        })
        membership = ClubMembership.objects.get(user=self.member)
        self.assertFalse(membership.show_on_profile)
        self.client.post(reverse("profile"), {
            "class_year": "2027", "major": "Biology",
            "clubs": "", "sports": ids, "original_memberships": ids, "hidden_groups": "",
        })
        membership.refresh_from_db()
        self.assertTrue(membership.show_on_profile)

    def test_hidden_members_stay_off_the_public_list(self):
        self.member_membership.show_on_profile = False
        self.member_membership.save()
        self.client.force_login(self.outsider)
        page = self.client.get(self.detail)
        self.assertNotContains(page, "Milo Eagle")
        self.assertContains(page, "1 member who keeps this club private")
        self.assertEqual(page.context["member_count"], 2)  # the total still counts them

    def test_admins_and_the_member_themself_still_see_hidden_members(self):
        self.member_membership.show_on_profile = False
        self.member_membership.save()
        for viewer in (self.leader, self.member):
            self.client.force_login(viewer)
            self.assertContains(self.client.get(self.detail), "Milo Eagle")

    def test_cannot_change_visibility_for_a_club_you_are_not_in(self):
        self.client.force_login(self.outsider)
        response = self.client.post(reverse("clubs_profile_visibility", args=[self.club.id]), {"show": "0"})
        self.assertEqual(response.status_code, 404)


class LeadershipTests(ClubSetup):
    def test_admin_can_add_another_admin(self):
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_make_admin", args=[self.club.id, self.member_membership.id]))
        self.assertEqual(self.role(self.member), "admin")
        self.assertEqual(self.role(self.leader), "admin")

    def test_admin_can_transfer_leadership(self):
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_transfer_admin", args=[self.club.id, self.member_membership.id]))
        self.assertEqual(self.role(self.member), "admin")
        self.assertEqual(self.role(self.leader), "member")

    def test_members_cannot_promote_themselves(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("clubs_make_admin", args=[self.club.id, self.member_membership.id]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.role(self.member), "member")

    def test_only_admin_cannot_step_down_or_leave(self):
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_step_down", args=[self.club.id]))
        self.assertEqual(self.role(self.leader), "admin")
        response = self.client.post(reverse("clubs_leave", args=[self.club.id]), {"source": "detail"})
        self.assertRedirects(response, self.detail)
        self.assertEqual(self.role(self.leader), "admin")

    def test_with_two_admins_one_can_step_down_or_leave(self):
        self.member_membership.role = "admin"
        self.member_membership.save()
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_step_down", args=[self.club.id]))
        self.assertEqual(self.role(self.leader), "member")

        self.leader_membership.role = "admin"
        self.leader_membership.save()
        self.client.post(reverse("clubs_leave", args=[self.club.id]), {"source": "detail"})
        self.assertFalse(ClubMembership.objects.filter(user=self.leader, club=self.club).exists())
        self.assertEqual(self.role(self.member), "admin")  # the club still has a leader

    def test_admin_can_remove_another_admins_role(self):
        self.member_membership.role = "admin"
        self.member_membership.save()
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_remove_admin", args=[self.club.id, self.member_membership.id]))
        self.assertEqual(self.role(self.member), "member")
        self.assertTrue(ClubMembership.objects.filter(user=self.member, club=self.club).exists())

    def test_removing_your_own_admin_role_never_leaves_zero_admins(self):
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_remove_admin", args=[self.club.id, self.leader_membership.id]))
        self.assertEqual(self.role(self.leader), "admin")

    def test_members_cannot_remove_admins(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("clubs_remove_admin", args=[self.club.id, self.leader_membership.id]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.role(self.leader), "admin")

    def test_club_page_shows_leadership_controls(self):
        self.member_membership.role = "admin"
        self.member_membership.save()
        self.client.force_login(self.leader)
        page = self.client.get(self.detail)
        self.assertContains(page, "Step down as admin")
        self.assertContains(page, "Remove admin role")
        self.assertContains(page, "2 admins")


class ClubChatTests(ClubSetup):
    def setUp(self):
        super().setUp()
        self.chat = reverse("clubs_chat", args=[self.club.id])

    def test_only_members_can_read_and_post(self):
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.detail), "Club chat")
        self.assertRedirects(
            self.client.post(self.chat, {"content": "  Meet at the trailhead.  "}),
            self.chat,
        )
        saved = ClubMessage.objects.get()
        self.assertEqual(saved.content, "Meet at the trailhead.")
        self.assertEqual(saved.sender, self.member)

        page = self.client.get(self.chat)
        self.assertContains(page, "Milo Eagle")
        self.assertContains(page, "Meet at the trailhead.")

        self.client.force_login(self.leader)
        notes = self.client.get(reverse("notifications:index"))
        self.assertContains(notes, "Milo Eagle in Outing Club")
        self.assertContains(notes, "Meet at the trailhead.")
        self.assertEqual(counts_for(self.leader)["club_chat_count"], 1)
        self.assertContains(self.client.get(self.chat), "Meet at the trailhead.")
        self.assertEqual(counts_for(self.leader)["club_chat_count"], 0)

        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(self.detail), "Club chat")
        self.assertEqual(self.client.get(self.chat).status_code, 403)
        self.assertEqual(self.client.post(self.chat, {"content": "I am not a member."}).status_code, 403)
        self.assertEqual(ClubMessage.objects.count(), 1)
        self.assertEqual(counts_for(self.outsider)["club_chat_count"], 0)

    def test_blank_messages_are_rejected_and_content_is_escaped(self):
        self.client.force_login(self.member)
        blank = self.client.post(self.chat, {"content": "   "})
        self.assertEqual(blank.status_code, 200)
        self.assertContains(blank, "Message cannot be empty.")
        self.assertEqual(ClubMessage.objects.count(), 0)

        self.client.post(self.chat, {"content": "<script>alert(1)</script>"})
        page = self.client.get(self.chat)
        self.assertNotContains(page, "<script>alert(1)</script>")
        self.assertContains(page, "&lt;script&gt;")

    def test_leaving_closes_the_chat_and_other_clubs_stay_separate(self):
        other = Club.objects.create(
            name="Chess Club", category="academic", description="Games", creator=self.leader,
        )
        ClubMembership.objects.create(user=self.leader, club=other, role="admin")
        self.client.force_login(self.leader)
        self.client.post(reverse("clubs_chat", args=[other.id]), {"content": "Knight to e4."})

        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("clubs_chat", args=[other.id])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("notifications:index")), "Chess Club")

        self.client.post(reverse("clubs_leave", args=[self.club.id]), {"source": "detail"})
        self.assertEqual(self.client.get(self.chat).status_code, 403)
        self.assertEqual(self.client.post(self.chat, {"content": "Still here?"}).status_code, 403)

    def test_joining_adds_you_and_an_admin_can_remove_you(self):
        self.client.force_login(self.outsider)
        self.client.post(reverse("clubs_join", args=[self.club.id]), {"source": "detail"})
        self.client.force_login(self.leader)
        page = self.client.get(self.chat)
        self.assertContains(page, "Omar Eagle")
        self.assertContains(page, "Milo Eagle")
        self.assertContains(page, "Lena Eagle")

        outsider_membership = ClubMembership.objects.get(user=self.outsider, club=self.club)
        self.client.force_login(self.member)
        self.assertEqual(
            self.client.post(
                reverse("clubs_remove_member", args=[self.club.id, outsider_membership.id]),
                {"next": self.chat},
            ).status_code,
            403,
        )
        self.assertTrue(ClubMembership.objects.filter(pk=outsider_membership.id).exists())

        self.client.force_login(self.leader)
        self.assertRedirects(
            self.client.post(
                reverse("clubs_remove_member", args=[self.club.id, self.member_membership.id]),
                {"next": self.chat},
            ),
            self.chat,
        )
        self.assertFalse(ClubMembership.objects.filter(user=self.member, club=self.club).exists())
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.chat).status_code, 403)
