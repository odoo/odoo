# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from unittest.mock import patch, PropertyMock

from odoo import Command, fields
from odoo.fields import Domain
from odoo.addons.bus.tests.common import pop_store_version
from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.mail.tools.discuss import Store
from odoo.tests.common import users, tagged, HttpCase, warmup


@tagged("is_query_count")
class TestDiscussFullPerformance(HttpCase, MailCommon):
    # Queries for _query_count_init_store (in order):
    #   2: hasCannedResponses
    #       - fetch res_groups_users_rel
    #       - search_count mail_canned_response
    #   23: store add odoobot and settings:
    #       - fetch res_partner (_read_format)
    #       - search res_users (_compute_im_status)
    #         [enterprise] search ai_agent (_compute_im_status ai override)
    #       - fetch res_users (_read_format)
    #       - search employee (_store_im_status_fields)
    #       - fetch res_users (_compute_im_status)
    #       - search presence (_compute_im_status)
    #       - fetch presence (_compute_im_status)
    #       - search res_users_settings (_find_or_create_for_user)
    #       - fetch hr_employee (_compute_work_location_type)
    #       - search hr_employee_location (_store_im_status_fields hr_homeworking override)
    #       - search hr_leave (_compute_leave_status)
    #       - read group resource_calendar_leaves (_compute_leave_status)
    #       5: is_off_hours (_store_im_status_fields override):
    #           - fetch hr_version (_get_employee_working_now)
    #           - fetch resource_calendar (_attendance_intervals_batch)
    #           - search resource_calendar_attendance (_attendance_intervals_batch)
    #           - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #           - search resource_calendar_leaves (_leave_intervals_batch)
    #       - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #       - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #       - fetch res_users_settings (_store_settings_fields)
    #       - search res_lang_res_users_settings_rel (livechat_lang_ids)
    #       - search im_livechat_expertise_res_users_settings_rel (livechat_expertise_ids)
    #       - search res_users_settings_volumes (volume_settings_ids)
    _query_count_init_store = 25
    # Queries for _query_count_init_messaging (in order):
    #   2: _search_is_member (for current user, first occurence _search_is_member for chathub given channel ids)
    #       - fetch res_users
    #       - fetch discuss_channel_member
    #   1. search discuss_channel (chathub given channel ids)
    #   36: init_messaging:
    #       - search_fetch discuss_channel (channels_domain)
    #       - fetch discuss_channel (_search_is_member)
    #       - search_fetch discuss_channel (odoobot chat)
    #       33: store add channel:
    #           - read group member (prefetch _compute_self_member_id from _compute_is_member)
    #           - read group member (_compute_invited_member_ids)
    #           - fetch discuss_channel_member (invited member, _compute_invited_member_ids)
    #           - search discuss_channel_rtc_session
    #           - fetch discuss_channel_rtc_session
    #           - search member (channel_member_ids)
    #           - fetch discuss_channel_member (manual prefetch)
    #           18: member:
    #               18: partner:
    #                   - search_fetch res_partner (partner)
    #                   - search res_users (partner.user_ids, _store_im_status_fields)
    #                     [enterprise] search ai_agent (_compute_im_status ai override)
    #                   - fetch res_users (_compute_im_status)
    #                   - search mail_presence (_compute_im_status)
    #                   - fetch mail_presence (_compute_im_status)
    #                   - search hr_employee (_store_im_status_fields override)
    #                   - fetch hr_employee (_compute_work_location_type)
    #                   - search hr_employee_location (_store_im_status_fields override)
    #                   - search hr_leave (_compute_leave_status)
    #                   - read group resource_calendar_leaves (_compute_leave_status)
    #                   5: is_off_hours (_store_im_status_fields override):
    #                       - fetch hr_version (_get_employee_working_now)
    #                       - fetch resource_calendar (_attendance_intervals_batch)
    #                       - search resource_calendar_attendance (_attendance_intervals_batch)
    #                       - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #                       - search resource_calendar_leaves (_leave_intervals_batch)
    #                   - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #                   - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #                   - fetch res_users (_read_format)
    #           - search bus_bus (_bus_last_id)
    #           - search_fetch ir_attachment (_compute_avatar_cache_key -> _compute_avatar_128)
    #           - [calendar] search calendar_event (calendar_event_ids, _compute_meeting_dt)
    #           - count discuss_channel_member (member_count)
    #           - _compute_message_needaction
    #           - search discuss_channel_res_groups_rel (group_ids)
    #           - _compute_message_unread
    #           - fetch res_groups (group_public_id)
    _query_count_init_messaging = 39
    # Queries for _query_count_messaging_menu_channels (in order):
    #   5: all tab:
    #       - fetch res_users (current persona, first occurrence)
    #       - search_fetch discuss_channel_member (pinned channel ids)
    #       - search discuss_channel JOIN member (is_member, first occurrence)
    #       2: load more (the priority domain first, then the rest):
    #           - search_fetch discuss_channel
    #   3: chat tab:
    #       - search_fetch discuss_channel_member (pinned channel ids)
    #       2: load more:
    #           - search_fetch discuss_channel
    #   4: channel tab:
    #       - search_fetch discuss_channel_member (pinned channel ids)
    #       - read group mail_message (needaction channel ids)
    #       2: load more:
    #           - search_fetch discuss_channel
    #   3: meeting tab:
    #       - search_fetch discuss_channel_member (pinned channel ids)
    #       2: load more:
    #           - search_fetch discuss_channel
    #   3: livechat tab:
    #       - search_fetch discuss_channel_member (pinned channel ids)
    #         [enterprise] search discuss_channel (social waiting live chats)
    #       2: load more:
    #           - search_fetch discuss_channel
    #   1: read group member (prefetch _compute_self_member_id)
    #   1: search discuss_channel (last message of each channel, add_channels_last_message)
    #   1: search mail_message (_compute_message_needaction)
    #   1: search discuss_channel (add_channels_last_needaction)
    #   42: channel _to_store_defaults:
    #       - read group member (_compute_invited_member_ids)
    #       - search discuss_channel_rtc_session
    #       - fetch discuss_channel_rtc_session
    #       - search member (channel_member_ids)
    #       - search channel JOIN member (channel_name_member_ids)
    #       - fetch discuss_channel_member (manual prefetch)
    #       26: member:
    #           - search im_livechat_channel_member_history (livechat member type)
    #           - fetch im_livechat_channel_member_history (livechat member type)
    #           20: partner:
    #               - fetch res_partner (partner)
    #               - search res_users (partner.user_ids, _store_im_status_fields)
    #                 [enterprise] search ai_agent (_compute_im_status ai override)
    #               - fetch res_users (_compute_im_status)
    #               - search mail_presence (_compute_im_status)
    #               - fetch mail_presence (_compute_im_status)
    #               - search hr_employee (_store_im_status_fields override)
    #               - fetch hr_employee (_compute_work_location_type)
    #               - search hr_employee_location (_store_im_status_fields override)
    #               - search hr_leave (_compute_leave_status)
    #               - read group resource_calendar_leaves (_compute_leave_status)
    #               5: is_off_hours (_store_im_status_fields override):
    #                   - fetch hr_version (_get_employee_working_now)
    #                   - fetch resource_calendar (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #                   - search resource_calendar_leaves (_leave_intervals_batch)
    #               - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #               - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #               - search_fetch res_users_settings (livechat username)
    #               - fetch res_users_settings (livechat username)
    #               - fetch res_users (_read_format)
    #           4: guest:
    #               - fetch mail_guest
    #               - search mail_presence (_compute_im_status)
    #               - fetch res_country (guest country)
    #               - fetch res_country (livechat override)
    #       - search bus_bus (_bus_last_id)
    #       - fetch ir_attachment (_compute_avatar_128)
    #       - [calendar] search calendar_event (calendar_event_ids, resolved upfront for the
    #         whole recordset)
    #       - count discuss_channel_member (member_count)
    #       - search discuss_channel_res_groups_rel (group_ids)
    #         [enterprise] fetch discuss_channel (sudo fields, ai_agent_id)
    #         [enterprise] search ai_session
    #       - fetch im_livechat_channel_member_history (requested_by_operator)
    #       - fetch livechat_expertise_ids
    #         [enterprise] search im_livechat_channel_im_user (livechat_channel_has_agents)
    #       - _compute_message_unread
    #       - fetch res_groups (group_ids)
    #       - fetch im_livechat_channel
    #   24: store add message:
    #       - search mail_message_reaction
    #       - fetch mail_message
    #       - search mail_message_schedule
    #       - search discuss_channel (linkedSubChannel)
    #       - search message_attachment_rel
    #       - search mail_message_res_partner_rel
    #       - fetch mail_message_reaction
    #       - search_fetch mail_poll (_compute_has_poll start_message_id)
    #       - search_fetch mail_poll (_compute_has_poll end_message_id)
    #       - search mail_message_link_preview
    #       - search mail_notification
    #       - search mail_message_res_partner_bookmarked_rel
    #       - search rating_rating
    #       - fetch mail_notification
    #       - search mail_message (_filter_accessible_from_query)
    #       - search discuss_call_history
    #       - fetch mail_message_subtype
    #       - fetch partner (author)
    #       - search user (author)
    #       - fetch user (author)
    #       - fetch discuss_call_history
    #       - search_fetch mail_call_artifact (_compute_recording_media)
    #       - search mail_message_schedule (last message of the needaction message)
    #       - search discuss_channel (linkedSubChannel of the needaction message)
    _query_count_messaging_menu_channels = 88
    # Queries for _query_count_init_messaging_with_chat_hub (in order):
    #   2: _search_is_member (for current user, first occurrence)
    #       - fetch res_users
    #       - search discuss_channel JOIN member
    #   3: init_messaging:
    #       - search_fetch discuss_channel (channels_domain)
    #       - fetch discuss_channel (_search_is_member)
    #       - search_fetch discuss_channel (odoobot chat)
    #   1: search discuss_channel (chat hub channel ids)
    #   1: read group member (prefetch _compute_self_member_id)
    #   1: search discuss_channel (last message of every channel of the request, _get_last_messages)
    #   32: store add channel, once for the channels of both fetches:
    #       - read group member (_compute_invited_member_ids)
    #       - fetch discuss_channel_member (invited member, _compute_invited_member_ids)
    #       - search discuss_channel_rtc_session
    #       - fetch discuss_channel_rtc_session
    #       - search member (channel_member_ids)
    #       - fetch discuss_channel_member (manual prefetch)
    #       18: member:
    #           18: partner:
    #               - fetch res_partner (partner)
    #               - search res_users (partner.user_ids, _store_im_status_fields)
    #                 [enterprise] search ai_agent (_compute_im_status ai override)
    #               - fetch res_users (_compute_im_status)
    #               - search mail_presence (_compute_im_status)
    #               - fetch mail_presence (_compute_im_status)
    #               - search hr_employee (_store_im_status_fields override)
    #               - fetch hr_employee (_compute_work_location_type)
    #               - search hr_employee_location (_store_im_status_fields override)
    #               - search hr_leave (_compute_leave_status)
    #               - read group resource_calendar_leaves (_compute_leave_status)
    #               5: is_off_hours (_store_im_status_fields override):
    #                   - fetch hr_version (_get_employee_working_now)
    #                   - fetch resource_calendar (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #                   - search resource_calendar_leaves (_leave_intervals_batch)
    #               - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #               - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #               - fetch res_users (_read_format)
    #       - search bus_bus (_bus_last_id)
    #       - search_fetch ir_attachment (_compute_avatar_cache_key -> _compute_avatar_128)
    #       - [calendar] search calendar_event (calendar_event_ids, _compute_meeting_dt)
    #       - search discuss_channel_res_groups_rel (group_ids)
    #       - count discuss_channel_member (member_count)
    #       - _compute_message_needaction
    #       - fetch res_groups (group_public_id)
    #       - _compute_message_unread
    #   22: store add message:
    #       - search mail_message_reaction
    #       - fetch mail_message
    #       - search mail_message_schedule
    #       - search discuss_channel (linkedSubChannel)
    #       - search message_attachment_rel
    #       - search mail_message_res_partner_rel
    #       - fetch mail_message_reaction
    #       - search_fetch mail_poll (_compute_has_poll start_message_id)
    #       - search_fetch mail_poll (_compute_has_poll end_message_id)
    #       - search mail_message_link_preview
    #       - search mail_notification
    #       - search mail_message_res_partner_bookmarked_rel
    #       - search rating_rating
    #       - fetch mail_notification
    #       - search mail_message (_filter_accessible_from_query)
    #       - search discuss_call_history (call_history_ids)
    #       - fetch mail_message_subtype
    #       - fetch res_partner (OdooBot, author of the call message)
    #       - search res_users (OdooBot partner.user_ids)
    #       - fetch res_users (OdooBot)
    #       - fetch discuss_call_history
    #       - search mail_call_artifact
    _query_count_init_messaging_with_chat_hub = 62
    # Queries for _query_count_page_load (in order):
    #   2: _search_is_member (for current user, first occurrence)
    #       - fetch res_users
    #       - search discuss_channel JOIN member
    #   3: init_messaging:
    #       - search_fetch discuss_channel (channels_domain)
    #       - fetch discuss_channel (_search_is_member)
    #       - search_fetch discuss_channel (odoobot chat)
    #   1: failures:
    #       - search mail_notification
    #   7: systray_get_activities:
    #       - search bus_bus (_bus_last_id)
    #       - search_fetch mail_activity (_search access check)
    #       - search mail_activity (_get_activity_groups)
    #       - fetch res_company_users_rel (company_ids, _divide_activities_in_groups)
    #       - fetch res_partner (_systray_get_calendar_event_domain)
    #       - search_read calendar_event (calendar _get_activity_groups override)
    #       - fetch res_role_res_users_rel (_get_activities_to_assign_count)
    #   3: initialize_counters, mail.message tabs:
    #       - search mail_message (_filter_accessible_from_query)
    #       - search mail_message_res_partner_bookmarked_rel (bookmark tab)
    #       - search mail_message (_filter_accessible_from_query, notification tab)
    #   8: initialize_counters, discuss.channel tabs:
    #       - search_fetch discuss_channel_member (unread channel ids)
    #       - read group mail_message (needaction channel ids)
    #       - search_fetch discuss_channel (important channels)
    #       - search_fetch discuss_channel_member (pinned channel ids, channel tab)
    #       - read group mail_message (needaction channel ids, channel tab)
    #       - search_fetch discuss_channel_member (pinned channel ids, chat tab)
    #       - search_fetch discuss_channel_member (pinned channel ids, livechat tab)
    #         [enterprise] search discuss_channel (social waiting live chats)
    #       - search_fetch discuss_channel_member (pinned channel ids, meeting tab)
    #   1: search discuss_channel (chat hub channel ids)
    #   1: read group member (prefetch _compute_self_member_id, chat hub channels)
    #   1: search discuss_channel (last message of every channel of the request, _get_last_messages)
    #   31: store add channel, once for the channels of both fetches:
    #       - read group member (_compute_invited_member_ids)
    #       - search discuss_channel_rtc_session
    #       - fetch discuss_channel_rtc_session
    #       - search member (channel_member_ids)
    #       - fetch discuss_channel_member (manual prefetch)
    #       18: member:
    #           18: partner:
    #               - search res_users (partner.user_ids, _store_im_status_fields)
    #                 [enterprise] search ai_agent (_compute_im_status ai override)
    #               - fetch res_users (_compute_im_status)
    #               - search mail_presence (_compute_im_status)
    #               - fetch mail_presence (_compute_im_status)
    #               - search hr_employee (_store_im_status_fields override)
    #               - fetch hr_employee (_compute_work_location_type)
    #               - search hr_employee_location (_store_im_status_fields override)
    #               - search hr_leave (_compute_leave_status)
    #               - read group resource_calendar_leaves (_compute_leave_status)
    #               5: is_off_hours (_store_im_status_fields override):
    #                   - fetch hr_version (_get_employee_working_now)
    #                   - fetch resource_calendar (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_attendance_intervals_batch)
    #                   - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #                   - search resource_calendar_leaves (_leave_intervals_batch)
    #               - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #               - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #               - fetch res_partner (partner)
    #               - fetch res_users (_read_format)
    #       - search bus_bus (_bus_last_id)
    #       - search_fetch ir_attachment (_compute_avatar_cache_key -> _compute_avatar_128)
    #       - [calendar] search calendar_event (calendar_event_ids, _compute_meeting_dt)
    #       - search discuss_channel_res_groups_rel (group_ids)
    #       - count discuss_channel_member (member_count)
    #       - _compute_message_needaction
    #       - fetch res_groups (group_public_id)
    #       - _compute_message_unread
    #   22: store add message:
    #       - search mail_message_reaction
    #       - fetch mail_message
    #       - search mail_message_schedule
    #       - search discuss_channel (linkedSubChannel)
    #       - search message_attachment_rel
    #       - search mail_message_res_partner_rel
    #       - fetch mail_message_reaction
    #       - search_fetch mail_poll (_compute_has_poll start_message_id)
    #       - search_fetch mail_poll (_compute_has_poll end_message_id)
    #       - search mail_message_link_preview
    #       - search mail_notification
    #       - search mail_message_res_partner_bookmarked_rel
    #       - search rating_rating
    #       - fetch mail_notification
    #       - search mail_message (_filter_accessible_from_query)
    #       - search discuss_call_history (call_history_ids)
    #       - fetch mail_message_subtype
    #       - fetch res_partner (OdooBot, author of the call message)
    #       - search res_users (OdooBot partner.user_ids)
    #       - fetch res_users (OdooBot)
    #       - fetch discuss_call_history
    #       - search mail_call_artifact
    _query_count_page_load = 80
    # Queries for _query_count_open_channel (in order):
    #   1: fetch res_users (current user)
    #   1: search discuss_channel JOIN member (_search_is_member, first occurrence)
    #   2: /discuss/channel/members:
    #       - search discuss_channel
    #       - search_fetch discuss_channel_member (unknown members)
    #   7: /discuss/channel/messages:
    #       - search discuss_channel
    #       - search mail_message (around, older messages)
    #       - search mail_message (around, newer messages)
    #       - search mail_notification (set_message_done)
    #       - update mail_notification (set_message_done)
    #       - count mail_notification (_get_needaction_count)
    #       - search discuss_channel (last message, _get_last_messages)
    #   3: store add channel and members:
    #       - count discuss_channel_member (member_count)
    #       - fetch discuss_channel
    #       - fetch discuss_channel_member (channel_role)
    #   17: member partners:
    #       - fetch res_partner (partner)
    #       - search res_users (partner.user_ids, _store_im_status_fields)
    #         [enterprise] search ai_agent (_compute_im_status ai override)
    #       - fetch res_users (_compute_im_status)
    #       - search mail_presence (_compute_im_status)
    #       - fetch res_users (_read_format)
    #       - search hr_employee (_store_im_status_fields override)
    #       - fetch hr_employee (_compute_work_location_type)
    #       - search hr_employee_location (_store_im_status_fields override)
    #       - search hr_leave (_compute_leave_status)
    #       - read group resource_calendar_leaves (_compute_leave_status)
    #       5: is_off_hours (_store_im_status_fields override):
    #           - fetch hr_version (_get_employee_working_now)
    #           - fetch resource_calendar (_attendance_intervals_batch)
    #           - search resource_calendar_attendance (_attendance_intervals_batch)
    #           - search resource_calendar_attendance (_work_intervals_batch hr_work_entry override)
    #           - search resource_calendar_leaves (_leave_intervals_batch)
    #       - search calendar_attendee (is_in_meeting, _store_im_status_fields override)
    #       - search discuss_channel_rtc_session (is_in_call, _store_im_status_fields)
    #   24: store add message:
    #       - search mail_message_reaction
    #       - fetch mail_message
    #       - search mail_message_schedule
    #       - search discuss_channel (linkedSubChannel)
    #       - search message_attachment_rel
    #       - search mail_message_res_partner_rel
    #       - fetch mail_message_reaction
    #       - search_fetch mail_poll (_compute_has_poll start_message_id)
    #       - search_fetch mail_poll (_compute_has_poll end_message_id)
    #       - search mail_message_link_preview
    #       - search mail_notification
    #       - search mail_message_res_partner_bookmarked_rel
    #       - fetch res_partner (author)
    #       - fetch mail_notification
    #       - search rating_rating
    #       - fetch res_partner (reactions)
    #       - fetch mail_message_subtype
    #   1: insert bus_bus (mail.message/mark_as_read)
    _query_count_open_channel = 49
    # Queries for _query_count_open_chatter (in order):
    #   5: /mail/thread/messages:
    #       - search res_partner (_get_thread_with_access)
    #       - fetch res_partner
    #       - fetch res_users (current user)
    #       - search mail_message (_resolve_messages)
    #       - search mail_notification (set_message_done)
    #   9: mail.thread:
    #       - search res_partner (_get_thread_with_access)
    #       - read group mail_followers (followersCount)
    #       - search_fetch mail_followers (selfFollower)
    #       - read group mail_followers (recipientsCount)
    #       - read group mail_message (pinned_message_count)
    #       - search_fetch mail_scheduled_message (scheduledMessages)
    #         [enterprise] search whatsapp_template (canSendWhatsapp)
    #       - search_fetch mail_activity (activities)
    #       - search ir_attachment (attachments)
    #       - search_fetch mail_followers (followers)
    #   1: search_fetch mail_followers (recipients)
    #   10: suggestedRecipients:
    #       - search_fetch mail_message (message_ids)
    #       - search mail_message (_filter_accessible_from_query)
    #       - search mail_message (_filter_accessible_from_query, ordered)
    #       - fetch mail_message
    #       - search mail_followers (message_follower_ids)
    #       - fetch res_partner (author of the last message)
    #       - search mail_alias_domain
    #       - fetch mail_alias_domain
    #       - search mail_alias
    #       - search res_users (partner.user_ids)
    #   15: store add message:
    #       - search mail_message_reaction
    #       - search mail_message_schedule
    #       - search message_attachment_rel
    #       - search mail_message_res_partner_rel
    #       - search mail_message_res_partner_cc_rel
    #       - search_fetch mail_poll (_compute_has_poll start_message_id)
    #       - search_fetch mail_poll (_compute_has_poll end_message_id)
    #       - search mail_message_link_preview
    #       - search mail_notification
    #       - search mail_message_res_partner_bookmarked_rel
    #       - search rating_rating
    #       - fetch res_partner (author)
    #       - search res_users (author)
    #       - fetch res_users (author)
    #       - fetch mail_message_subtype
    _query_count_open_chatter = 40

    def setUp(self):
        super().setUp()
        self.maxDiff = None
        self.group_user = self.env.ref('base.group_user')
        self.livechat_user = self.env.ref("im_livechat.im_livechat_group_user")
        self.password = 'Pl1bhD@2!kXZ'
        self.users = self.env['res.users'].create([
            {
                'email': 'e.e@example.com',
                'group_ids': [Command.link(self.group_user.id), Command.link(self.livechat_user.id)],
                'login': 'emp',
                'name': 'Ernest Employee',
                'notification_type': 'inbox',
                'odoobot_state': 'disabled',
                'password': self.password,
                'signature': '--\nErnest',
                'tz': 'Europe/Brussels',
            },
            {'name': 'test1', 'login': 'test1', 'password': self.password, 'email': 'test1@example.com', 'country_id': self.env.ref('base.in').id},
            {'name': 'test2', 'login': 'test2', 'email': 'test2@example.com'},
            {'name': 'test3', 'login': 'test3'},
            {'name': 'test4', 'login': 'test4'},
            {'name': 'test5', 'login': 'test5'},
            {'name': 'test6', 'login': 'test6'},
            {'name': 'test7', 'login': 'test7'},
            {'name': 'test8', 'login': 'test8'},
            {'name': 'test9', 'login': 'test9'},
            {'name': 'test10', 'login': 'test10'},
            {'name': 'test11', 'login': 'test11'},
            {'name': 'test12', 'login': 'test12'},
            {'name': 'test13', 'login': 'test13'},
            {'name': 'test14', 'login': 'test14'},
            {'name': 'test15', 'login': 'test15'},
        ])
        self.env.ref("base.partner_root").tz = "Europe/Brussels"
        self.employees = self.env['hr.employee'].create([{
            'user_id': user.id,
        } for user in self.users])
        self.work_entry_type = self.env['hr.work.entry.type'].create({
            'requires_allocation': False,
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.leaves = self.env['hr.leave'].with_context(leave_fast_create=True).create([{
            'request_date_from': fields.Datetime.today() + relativedelta(days=-2),
            'request_date_to': fields.Datetime.today() + relativedelta(days=2),
            'employee_id': employee.id,
            'work_entry_type_id': self.work_entry_type.id,
        } for employee in self.employees])
        self.authenticate(self.users[0].login, self.password)
        Channel = self.env["discuss.channel"].with_user(self.users[0])
        self.channel_general = self.env.ref('mail.channel_all_employees')  # Unfortunately #general cannot be deleted. Assertions below assume data from a fresh db with demo.
        self.channel_general.message_ids.unlink() # Remove messages to avoid depending on demo data.
        self.channel_general.discuss_category_id = False  # Remove category to avoid depending on demo data.
        self.channel_general.last_interest_dt = False  # Reset state
        self.channel_general.channel_member_ids.sudo().last_interest_dt = False  # Reset state
        self.env['discuss.channel'].sudo().search([('id', '!=', self.channel_general.id)]).unlink()
        self.user_root = self.env.ref('base.user_root')
        # create public channels
        self.channel_channel_public_1 = Channel._create_channel(
            name="public channel 1", group_id=None
        )
        self.channel_channel_public_1._add_members(users=self.users[0] | self.users[2] | self.users[3] | self.users[4] | self.users[8])
        self.channel_channel_public_2 = Channel._create_channel(
            name="public channel 2", group_id=None
        )
        self.channel_channel_public_2._add_members(users=self.users[0] | self.users[2] | self.users[4] | self.users[7] | self.users[9])
        # create group-restricted channels
        self.channel_channel_group_1 = Channel._create_channel(
            name="group restricted channel 1", group_id=self.env.ref("base.group_user").id
        )
        self.channel_channel_group_1._add_members(users=self.users[0] | self.users[2] | self.users[3] | self.users[6] | self.users[12])
        self.channel_channel_group_2 = Channel._create_channel(
            name="group restricted channel 2", group_id=self.env.ref("base.group_user").id
        )
        self.channel_channel_group_2._add_members(users=self.users[0] | self.users[2] | self.users[6] | self.users[7] | self.users[13])
        self.channel_channel_group_3 = Channel._create_channel(
            name="group restricted channel 3 (archived)", group_id=self.env.ref("base.group_user").id
        )
        self.channel_channel_group_3._add_members(users=self.users[0] | self.users[2])
        self.channel_channel_group_4 = Channel._create_channel(
            name="group restricted channel 4 (muted)", group_id=self.env.ref("base.group_user").id
        )
        self.channel_channel_group_4._add_members(users=self.users[0] | self.users[2])
        # create chats
        self.channel_chat_1 = Channel._get_or_create_chat((self.users[0] + self.users[14]).partner_id.ids)
        self.channel_chat_2 = Channel._get_or_create_chat((self.users[0] + self.users[15]).partner_id.ids)
        self.channel_chat_3 = Channel._get_or_create_chat((self.users[0] + self.users[2]).partner_id.ids)
        self.channel_chat_4 = Channel._get_or_create_chat((self.users[0] + self.users[3]).partner_id.ids)
        # create groups
        self.channel_group_1 = Channel._create_group(self.users[0] + self.users[12])
        # create livechats
        self.im_livechat_channel = self.env['im_livechat.channel'].sudo().create({'name': 'support', 'user_ids': [Command.link(self.users[0].id)]})
        self.env['mail.presence']._update_presence(self.users[0])
        self.authenticate('test1', self.password)
        self.channel_livechat_1 = Channel.browse(
            self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {
                    "channel_id": self.im_livechat_channel.id,
                    "previous_operator_id": self.users[0].partner_id.id,
                },
            )["channel_id"]
        )
        self.channel_livechat_1.with_user(self.users[1]).message_post(body="test", message_type="comment")
        self.authenticate(None, None)
        with patch(
            "odoo.http.geoip.GeoIP.country_code",
            new_callable=PropertyMock(return_value=self.env.ref("base.be").code),
        ):
            self.channel_livechat_2 = Channel.browse(
                self.make_jsonrpc_request(
                    "/im_livechat/get_session",
                    {
                        "channel_id": self.im_livechat_channel.id,
                        "previous_operator_id": self.users[0].partner_id.id,
                    },
                )["channel_id"]
            )
        self.guest = self.channel_livechat_2.channel_member_ids.guest_id.sudo()
        self.make_jsonrpc_request("/mail/message/post", {
            "post_data": {
                "body": "test",
                "message_type": "comment",
            },
            "thread_id": self.channel_livechat_2.id,
            "thread_model": "discuss.channel",
        }, cookies={
            self.guest._cookie_name: self.guest._format_auth_cookie(),
        })
        # add needaction messages
        self.users[0].notification_type = 'inbox'
        self.message_0 = self.channel_channel_public_1.message_post(
            body="test",
            message_type="comment",
            author_id=self.users[2].partner_id.id,
            partner_ids=self.users[0].partner_id.ids,
        )
        self.channel_channel_public_1.with_user(self.users[0]).self_member_id._mark_as_read(
            self.message_0.id,
        )
        # add bookmark
        self.message_0.bookmarked_partner_ids = [Command.link(self.users[0].partner_id.id)]
        self.env.company.sudo().name = 'YourCompany'
        # add unread messages
        self.channel_channel_group_3.with_user(self.users[2]).message_post(
            body="archived_channel's message",
            message_type="comment",
            author_id=self.users[2].partner_id.id,
        )
        self.channel_channel_group_4.with_user(self.users[2]).message_post(
            body="muted_channel's message",
            message_type="comment",
            author_id=self.users[2].partner_id.id,
        )
        # add call invitation
        member_0 = self.channel_channel_group_1.with_user(self.users[0]).self_member_id
        member_2 = self.channel_channel_group_1.with_user(self.users[2]).self_member_id
        self.channel_channel_group_1_invited_member = member_0
        # sudo: discuss.channel.rtc.session - creating a session in a test file
        data = {"channel_id": self.channel_channel_group_1.id, "channel_member_id": member_2.id}
        session = self.env["discuss.channel.rtc.session"].sudo().create(data)
        member_0.rtc_inviting_session_id = session
        # add some reactions with different users on different messages
        self.message_1 = self.channel_general.message_post(
            body="test", message_type="comment", author_id=self.users[0].partner_id.id
        )
        self.authenticate(self.users[0].login, self.password)
        self._add_reactions(self.message_0, ["😊", "😏"])
        self._add_reactions(self.message_1, ["😊"])
        self.authenticate(self.users[1].login, self.password)
        self._add_reactions(self.message_0, ["😊", "😏"])
        self._add_reactions(self.message_1, ["😊", "😁"])
        self.authenticate(self.users[2].login, self.password)
        self._add_reactions(self.message_0, ["😊", "😁"])
        self._add_reactions(self.message_1, ["😊", "😁", "👍"])
        self.message_2 = self.users[2].partner_id.message_post(
            body="test",
            message_type="comment",
            author_id=self.users[3].partner_id.id,
        )
        # add archive / muted on channels
        self.channel_channel_group_3.active = False
        self.channel_channel_group_4.with_user(
            self.users[0],
        ).self_member_id.mute_until_dt = datetime.max
        self.env.cr.precommit.run()  # trigger the creation of bus.bus records

    def _add_reactions(self, message, reactions):
        for reaction in reactions:
            self.make_jsonrpc_request(
                "/mail/message/reaction",
                {
                    "action": "add",
                    "content": reaction,
                    "message_id": message.id,
                },
            )

    def _run_test(self, /, *, fn, count, results, preserve_order=True):
        self.authenticate(self.users[0].login, self.password)
        self.env["res.lang"]._get_data(code="en_US")  # cache language for validation
        with self.assertQueryCount(emp=count):
            if self.warm:
                with self.env.cr._enable_logging():
                    res = fn()
            else:
                res = fn()
        pop_store_version(res)
        if not preserve_order:
            res = self._sort_store_records(res)
            results = self._sort_store_records(results)
        self.assertEqual(res, results)

    @staticmethod
    def _sort_store_records(data):
        """Sort the records of each model of a store payload by id."""
        return {
            model: sorted(records, key=lambda record: record["id"])
            if isinstance(records, list)
            else records
            for model, records in data.items()
        }

    @freeze_time("2025-04-22 21:18:33")
    @users('emp')
    @warmup
    def test_10_init_store_data(self):
        """Test performance of `_store_init_global_fields`."""

        def test_fn():
            field_list = self.users[0].with_user(self.users[0])._store_init_global_fields
            return Store().add_global_values(field_list)._build_result()

        self._run_test(
            fn=test_fn,
            count=self._query_count_init_store,
            results=self._get_init_store_data_result(),
        )

    @freeze_time("2025-04-22 21:18:33")
    @users('emp')
    @warmup
    def test_20_init_messaging(self):
        """Test performance of `init_messaging`."""
        self._run_test(
            fn=lambda: self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        ["discuss.channel", {"ids": self.channel_chat_1.ids}],
                        "init_messaging",
                    ],
                },
            ),
            count=self._query_count_init_messaging,
            results=self._get_init_messaging_result(),
        )

    def _load_messaging_menu_tabs(self):
        """Simulate the messaging menu loading the first page of each of its channel tabs."""
        return self.make_jsonrpc_request(
            "/mail/store",
            {
                "fetch_params": [
                    [
                        "/mail/messaging_menu/discuss.channel/load_more",
                        {"tab_id": tab_id, "limit": 20},
                    ]
                    for tab_id in ("all", "chat", "channel", "meeting", "livechat")
                ],
            },
        )

    @freeze_time("2025-04-22 21:18:33")
    @users("emp")
    @warmup
    def test_30_messaging_menu_channels(self):
        """Test performance of the channel tabs of the messaging menu.

        The order of the store records is ignored: the load more route orders channels by
        `last_interest_dt`, which depends on the wall clock during `setUp`.
        """
        self._run_test(
            fn=self._load_messaging_menu_tabs,
            count=self._query_count_messaging_menu_channels,
            results=self._get_messaging_menu_channels_result(),
            preserve_order=False,
        )

    @freeze_time("2025-04-22 21:18:33")
    @users("emp")
    @warmup
    def test_40_init_messaging_with_chat_hub(self):
        """Test performance of `init_messaging` batched with the chat hub fetching its channels
        with their last message, as on a page reload with chat windows open: the channel fields of
        both fetches are formatted in a single batch."""
        chat_hub_channels = (
            self.channel_general
            + self.channel_chat_2
            + self.channel_chat_3
            + self.channel_channel_public_1
        )
        self._run_test(
            fn=lambda: self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        "init_messaging",
                        [
                            "discuss.channel",
                            {"ids": chat_hub_channels.ids, "with_last_message": True},
                        ],
                    ],
                },
            ),
            count=self._query_count_init_messaging_with_chat_hub,
            results=self._get_init_messaging_with_chat_hub_result(),
            preserve_order=False,
        )

    @freeze_time("2025-04-22 21:18:33")
    @users("emp")
    @warmup
    def test_50_page_load(self):
        """Test performance of the fetches of a page load of an internal user with chat windows
        open, all batched in a single request by the web client."""
        chat_hub_channels = (
            self.channel_general
            + self.channel_chat_2
            + self.channel_chat_3
            + self.channel_channel_public_1
        )
        self._run_test(
            fn=lambda: self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        "init_messaging",
                        "failures",
                        "systray_get_activities",
                        [
                            "/mail/messaging_menu/initialize_counters",
                            {
                                "filter_id_by_tab_id_by_record_type": {
                                    "discuss.channel": {
                                        "channel": None,
                                        "chat": None,
                                        "livechat": None,
                                        "meeting": "meeting_today",
                                    },
                                    "mail.message": {
                                        "bookmark": None,
                                        "notification": "notification_unread",
                                    },
                                },
                            },
                        ],
                        [
                            "discuss.channel",
                            {"ids": chat_hub_channels.ids, "with_last_message": True},
                        ],
                    ],
                },
            ),
            count=self._query_count_page_load,
            results=self._get_page_load_result(),
            preserve_order=False,
        )

    @freeze_time("2025-04-22 21:18:33")
    @users("emp")
    @warmup
    def test_60_open_channel(self):
        """Test performance of opening a channel: its members and its messages around the last
        seen one, in a single request."""
        channel = self.channel_channel_public_1
        member_0 = channel.with_user(self.users[0]).self_member_id
        fetch_params = [
            [
                "/discuss/channel/members",
                {"channel_id": channel.id, "known_member_ids": member_0.ids},
            ],
            [
                "/discuss/channel/messages",
                {
                    "channel_id": channel.id,
                    "fetch_params": {"around": member_0.new_message_separator, "limit": 60},
                },
                1,
            ],
        ]
        self._run_test(
            fn=lambda: self.make_jsonrpc_request("/mail/store", {"fetch_params": fetch_params}),
            count=self._query_count_open_channel,
            results=self._get_open_channel_result(),
            preserve_order=False,
        )

    @freeze_time("2025-04-22 21:18:33")
    @users("emp")
    @warmup
    def test_70_open_chatter(self):
        """Test performance of opening the chatter of a record: its messages and its thread data,
        in a single request."""
        partner = self.users[2].partner_id
        self._run_test(
            fn=lambda: self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/mail/thread/messages",
                            {
                                "fetch_params": {"limit": 30},
                                "thread_id": partner.id,
                                "thread_model": "res.partner",
                            },
                            1,
                        ],
                        [
                            "mail.thread",
                            {
                                "request_list": [
                                    "activities",
                                    "attachments",
                                    "contact_fields",
                                    "defaultSubject",
                                    "followers",
                                    "pinned_message_count",
                                    "scheduledMessages",
                                    "showSubjectInSmallComposer",
                                    "suggestedRecipients",
                                    "suggestedSubject",
                                ],
                                "thread_id": partner.id,
                                "thread_model": "res.partner",
                            },
                        ],
                    ],
                },
            ),
            count=self._query_count_open_chatter,
            results=self._get_open_chatter_result(),
            preserve_order=False,
        )

    def _get_init_store_data_result(self):
        """Returns the result of a call to init_messaging.
        The point of having a separate getter is to allow it to be overriden.
        """
        xmlid_to_res_id = self.env["ir.model.data"]._xmlid_to_res_id
        user_0 = self.users[0]
        partner_0 = user_0.partner_id
        return {
            "hr.employee": [
                self._res_for_employee(self.employees[0]),
            ],
            "res.partner": self._filter_partners_fields(
                {
                    "active": False,
                    "agent_ids": [],
                    "avatar_128_access_token": self.partner_root._get_avatar_128_access_token(),
                    "email_normalized": "odoobot@example.com",
                    "id": self.partner_root.id,
                    "is_company": False,
                    "main_user_id": self.user_root.id,
                    "name": "OdooBot",
                    "partner_share": False,
                    "tz": "Europe/Brussels",
                    "user_ids": [],
                    "write_date": fields.Datetime.to_string(self.partner_root.write_date),
                },
                {
                    "active": True,
                    "agent_ids": [],
                    "avatar_128_access_token": partner_0._get_avatar_128_access_token(),
                    "id": partner_0.id,
                    "main_user_id": self.users[0].id,
                    "name": "Ernest Employee",
                    "tz": "Europe/Brussels",
                    "user_ids": self.users[0].ids,
                    "write_date": fields.Datetime.to_string(partner_0.write_date),
                },
            ),
            "res.users": self._filter_users_fields(
                {
                    "all_employee_ids": [],
                    "id": self.user_root.id,
                    "partner_id": self.partner_root.id,
                    "share": False,
                    "active": False,
                    "status_message": False,
                },
                {
                    "all_employee_ids": [self.employees[0].id],
                    "should_display_in_call_im_status": False,
                    "id": user_0.id,
                    "im_status": "online",
                    "im_status_access_token": user_0._get_im_status_access_token(),
                    "is_in_call": False,
                    "is_in_meeting": False,
                    "is_admin": False,
                    "is_livechat_manager": False,
                    "notification_type": "inbox",
                    "partner_id": partner_0.id,
                    "res_users_settings_id": user_0.res_users_settings_id.id,
                    "share": False,
                    "signature": ["markup", str(user_0.signature)],
                    "status_message": False,
                },
            ),
            "res.users.settings": [
                {
                    "channel_notifications": False,
                    "id": user_0.res_users_settings_id.id,
                    "livechat_expertise_ids": [],
                    "livechat_lang_ids": [],
                    "livechat_username": False,
                    "volume_settings_ids": [],
                },
            ],
            "Store": {
                "channel_types_with_seen_infos": sorted(["chat", "group", "livechat"]),
                "action_discuss_id": xmlid_to_res_id("mail.action_discuss"),
                "emailActivityTypeId": xmlid_to_res_id("mail.mail_activity_data_email"),
                "hasCannedResponses": True,
                "hasGifPickerFeature": False,
                "hasLinkPreviewFeature": True,
                "has_access_livechat": True,
                "hasMessageTranslationFeature": False,
                "has_access_create_lead": False,
                "internalUserGroupId": self.env.ref("base.group_user").id,
                "mt_comment": self.env.ref("mail.mt_comment").id,
                "mt_important_notification": self.env.ref("mail.mt_important_notification").id,
                "mt_note": self.env.ref("mail.mt_note").id,
                "odoobot": self.user_root.partner_id.id,
                "self_user": self.users[0].id,
            },
        }

    def _get_init_messaging_result(self):
        """Returns the result of a call to init_messaging.
        The point of having a separate getter is to allow it to be overriden.
        """
        return {
            "discuss.channel": self._filter_channels_fields(
                self._expected_result_for_channel(self.channel_chat_1),
                self._expected_result_for_channel(self.channel_channel_group_1),
            ),
            "discuss.channel.member": [
                self._res_for_member(self.channel_chat_1, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_1, self.users[14].partner_id),
                self._res_for_member(self.channel_channel_group_1, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_group_1, self.users[2].partner_id),
            ],
            "discuss.channel.rtc.session": [
                self._expected_result_for_rtc_session(self.channel_channel_group_1, self.users[2]),
            ],
            "res.groups": [{'full_name': 'Role / User', 'id': self.env.ref("base.group_user").id}],
            "res.partner": self._filter_partners_fields(
                self._expected_result_for_persona(self.users[0]),
                self._expected_result_for_persona(self.users[14]),
                self._expected_result_for_persona(self.users[2], only_inviting=True),
            ),
            "res.users": self._filter_users_fields(
                self._res_for_user(self.users[0]),
                self._res_for_user(self.users[14]),
                self._res_for_user(self.users[2], only_inviting=True),
            ),
            "hr.employee": [
                self._res_for_employee(self.users[0].employee_ids[0]),
                self._res_for_employee(self.users[14].employee_ids[0]),
                self._res_for_employee(self.users[2].employee_ids[0]),
            ],
        }

    def _get_init_messaging_with_chat_hub_result(self):
        """Returns the result of `init_messaging` batched with the chat hub fetching its channels
        with their last message."""
        partner_1 = self.users[1].partner_id
        return {
            "discuss.call.history": [
                {
                    "duration_hour": self.channel_channel_group_1.call_history_ids.duration_hour,
                    "end_dt": False,
                    "has_recording": False,
                    "id": self.channel_channel_group_1.call_history_ids.id,
                },
            ],
            "discuss.channel": self._filter_channels_fields(
                self._expected_result_for_channel(
                    self.channel_channel_group_1, last_message_fetched=True
                ),
                self._expected_result_for_channel(self.channel_general, last_message_fetched=True),
                self._expected_result_for_channel(
                    self.channel_channel_public_1, last_message_fetched=True
                ),
                self._expected_result_for_channel(self.channel_chat_2, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_chat_3, last_message_fetched=True),
            ),
            "discuss.channel.member": [
                self._res_for_member(self.channel_channel_group_1, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_group_1, self.users[2].partner_id),
                self._res_for_member(self.channel_general, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_public_1, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_2, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_2, self.users[15].partner_id),
                self._res_for_member(self.channel_chat_3, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_3, self.users[2].partner_id),
            ],
            "discuss.channel.rtc.session": [
                self._expected_result_for_rtc_session(self.channel_channel_group_1, self.users[2]),
            ],
            "mail.message": self._filter_messages_fields(
                self._expected_result_for_message(self.channel_general),
                self._expected_result_for_message(self.channel_channel_public_1),
                self._expected_result_for_message(self.channel_channel_group_1),
            ),
            "mail.notification": [
                self._expected_result_for_notification(self.channel_channel_public_1),
            ],
            "mail.message.subtype": [
                {"description": False, "id": self.env.ref("mail.mt_note").id},
                {"description": False, "id": self.env.ref("mail.mt_important_notification").id},
            ],
            "mail.thread": self._filter_threads_fields(
                self._expected_result_for_thread(self.channel_general),
                self._expected_result_for_thread(self.channel_channel_public_1),
                self._expected_result_for_thread(self.channel_channel_group_1),
            ),
            "res.groups": [{"full_name": "Role / User", "id": self.env.ref("base.group_user").id}],
            "res.partner": self._filter_partners_fields(
                self._expected_result_for_persona(self.users[0], also_notification=True),
                {
                    "avatar_128_access_token": partner_1._get_avatar_128_access_token(),
                    "id": partner_1.id,
                    "name": "test1",
                    "write_date": fields.Datetime.to_string(partner_1.write_date),
                },
                self._expected_result_for_persona(self.users[2]),
                self._expected_result_for_persona(self.users[15]),
                self._expected_result_for_persona(self.user_root),
            ),
            "res.users": self._filter_users_fields(
                self._res_for_user(self.users[0]),
                self._res_for_user(self.users[2]),
                self._res_for_user(self.users[15]),
                self._res_for_user(self.user_root),
            ),
            "hr.employee": [
                self._res_for_employee(self.users[0].employee_ids[0]),
                self._res_for_employee(self.users[2].employee_ids[0]),
                self._res_for_employee(self.users[15].employee_ids[0]),
            ],
        }

    def _get_page_load_result(self):
        """Returns the result of the fetches of a page load with chat windows open."""
        # sudo: bus.bus: reading non-sensitive last id
        bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
        return {
            **self._get_init_messaging_with_chat_hub_result(),
            "MessagingMenuTab": [
                {"id": "bookmark", "init_counter_ids": self.message_0.ids},
                {
                    "id": "channel",
                    "init_counter_ids": (
                        self.channel_general
                        + self.channel_channel_public_1
                        + self.channel_channel_group_1
                    ).ids,
                },
                {"id": "chat", "init_counter_ids": []},
                {
                    "id": "livechat",
                    "init_counter_ids": (self.channel_livechat_1 + self.channel_livechat_2).ids,
                },
                {"id": "meeting", "init_counter_ids": []},
                {"id": "notification", "init_counter_ids": []},
            ],
            "Store": {
                "activities_to_assign_count": 0,
                "activityCounter": 0,
                "activity_counter_bus_id": bus_last_id,
                "activity_groups": [],
            },
        }

    def _get_open_channel_result(self):
        """Returns the result of opening a channel: its members and its messages."""
        channel = self.channel_channel_public_1
        first_message = channel.message_ids.sorted("id")[:1]
        user_0 = self.users[0]
        partner_0 = user_0.partner_id
        partner_1 = self.users[1].partner_id
        other_users = self.users[2] + self.users[3] + self.users[4] + self.users[8]
        return {
            "DataResponse": [
                {
                    "_resolve": True,
                    "id": 1,
                    "messages": [self.message_0.id, first_message.id],
                },
            ],
            "discuss.channel": [
                {"id": channel.id, "last_message_fetched": True, "member_count": 5},
            ],
            "discuss.channel.member": [
                self._res_for_member(channel, user.partner_id) for user in other_users
            ],
            "hr.employee": [self._res_for_employee(user.employee_ids) for user in other_users],
            "mail.message": self._filter_messages_fields(
                {
                    **self._expected_result_for_message(channel),
                    "needaction": False,
                    "needaction_done": True,
                },
                {
                    "attachment_ids": [],
                    "author_guest_id": False,
                    "author_id": partner_0.id,
                    "body": [
                        "markup",
                        '<div class="o_mail_notification">created this channel.</div>',
                    ],
                    "create_date": fields.Datetime.to_string(first_message.create_date),
                    "date": fields.Datetime.to_string(first_message.date),
                    "default_subject": "public channel 1",
                    "email_from": '"Ernest Employee" <e.e@example.com>',
                    "id": first_message.id,
                    "incoming_email_cc": False,
                    "incoming_email_to": False,
                    "is_bookmarked": False,
                    "linkedSubChannel": False,
                    "message_link_preview_ids": [],
                    "message_type": "notification",
                    "model": "discuss.channel",
                    "needaction": False,
                    "needaction_done": False,
                    "notification_ids": [],
                    "parent_id": False,
                    "partner_ids": [],
                    "pinned_at": False,
                    "rating_id": False,
                    "reactions": [],
                    "record_name": "public channel 1",
                    "reply_to": '"Ernest Employee" <catchall.test@test.mycompany.com>',
                    "res_id": channel.id,
                    "scheduledDatetime": False,
                    "subject": False,
                    "subtype_id": self.env.ref("mail.mt_comment").id,
                    "thread": {"id": channel.id, "model": "discuss.channel"},
                    "write_date": fields.Datetime.to_string(first_message.write_date),
                },
            ),
            "mail.message.subtype": [
                {"description": False, "id": self.env.ref("mail.mt_note").id},
                {"description": False, "id": self.env.ref("mail.mt_comment").id},
            ],
            "mail.notification": [self._expected_result_for_notification(channel)],
            "mail.thread": self._filter_threads_fields(
                self._expected_result_for_thread(channel),
            ),
            "res.partner": self._filter_partners_fields(
                *(self._expected_result_for_persona(user) for user in other_users),
                {
                    "avatar_128_access_token": partner_0._get_avatar_128_access_token(),
                    "email_normalized": "e.e@example.com",
                    "id": partner_0.id,
                    "is_company": False,
                    "main_user_id": user_0.id,
                    "name": "Ernest Employee",
                    "write_date": fields.Datetime.to_string(partner_0.write_date),
                },
                {
                    "avatar_128_access_token": partner_1._get_avatar_128_access_token(),
                    "id": partner_1.id,
                    "name": "test1",
                    "write_date": fields.Datetime.to_string(partner_1.write_date),
                },
            ),
            "res.users": self._filter_users_fields(
                *(self._res_for_user(user) for user in other_users),
                {"id": user_0.id, "partner_id": partner_0.id, "share": False},
            ),
        }

    def _get_open_chatter_result(self):
        """Returns the result of opening the chatter of a record: its messages and its thread."""
        partner = self.users[2].partner_id
        partner_3 = self.users[3].partner_id
        creation_message = partner.message_ids - self.message_2
        common_message_data = {
            "attachment_ids": [],
            "author_guest_id": False,
            "body": ["markup", "<p>test</p>"],
            "create_date": fields.Datetime.to_string(self.message_2.create_date),
            "default_subject": "test2",
            "incoming_email_cc": False,
            "incoming_email_to": False,
            "is_bookmarked": False,
            "message_link_preview_ids": [],
            "message_type": "comment",
            "model": "res.partner",
            "needaction": False,
            "needaction_done": False,
            "notification_ids": [],
            "partner_cc_ids": [],
            "partner_ids": [],
            "pinned_at": False,
            "rating_id": False,
            "reactions": [],
            "record_name": "test2",
            "res_id": partner.id,
            "scheduledDatetime": False,
            "subject": False,
            "subtype_id": self.env.ref("mail.mt_note").id,
            "thread": {"id": partner.id, "model": "res.partner"},
            "write_date": fields.Datetime.to_string(self.message_2.write_date),
        }
        return {
            "DataResponse": [
                {
                    "_resolve": True,
                    "id": 1,
                    "messages": [self.message_2.id, creation_message.id],
                },
            ],
            "mail.message": self._filter_messages_fields(
                {
                    **common_message_data,
                    "author_id": partner_3.id,
                    "date": fields.Datetime.to_string(self.message_2.date),
                    "email_from": False,
                    "id": self.message_2.id,
                    "reply_to": '"test3" <catchall.test@test.mycompany.com>',
                },
                {
                    **common_message_data,
                    "author_id": self.partner_root.id,
                    "body": ["markup", "<p>Contact created</p>"],
                    "create_date": fields.Datetime.to_string(creation_message.create_date),
                    "date": fields.Datetime.to_string(creation_message.date),
                    "email_from": '"OdooBot" <odoobot@example.com>',
                    "id": creation_message.id,
                    "message_type": "notification",
                    "reply_to": '"OdooBot" <catchall.test@test.mycompany.com>',
                    "write_date": fields.Datetime.to_string(creation_message.write_date),
                },
            ),
            "mail.message.subtype": [
                {"description": False, "id": self.env.ref("mail.mt_note").id},
            ],
            "mail.thread": [
                {
                    "activities": [],
                    "areAttachmentsLoaded": True,
                    "attachments": [],
                    "canPostOnReadonly": True,
                    "defaultSubject": "test2",
                    "display_name": "test2",
                    "followers": [],
                    "followersCount": 0,
                    "hasReadAccess": True,
                    "hasWriteAccess": False,
                    "has_mail_thread": True,
                    "id": partner.id,
                    "isLoadingAttachments": False,
                    "model": "res.partner",
                    "partner_fields": [],
                    "pinned_message_count": 0,
                    "primary_email_field": "email",
                    "recipients": [],
                    "recipientsCount": 0,
                    "scheduledMessages": [],
                    "selfFollower": False,
                    "suggestedRecipients": [
                        {
                            "create_values": {},
                            "email": "test2@example.com",
                            "name": "test2",
                            "partner_id": partner.id,
                            "recipient_type": "to",
                        },
                    ],
                },
            ],
            "res.partner": self._filter_partners_fields(
                {
                    "avatar_128_access_token": partner_3._get_avatar_128_access_token(),
                    "id": partner_3.id,
                    "is_company": False,
                    "main_user_id": self.users[3].id,
                    "name": "test3",
                    "write_date": fields.Datetime.to_string(partner_3.write_date),
                },
                self._expected_result_for_persona(self.user_root),
            ),
            "res.users": self._filter_users_fields(
                {"id": self.users[3].id, "partner_id": partner_3.id, "share": False},
                self._res_for_user(self.user_root),
            ),
        }

    def _get_messaging_menu_channels_result(self):
        """Returns the result of loading the channel tabs of the messaging menu.
        The point of having a separate getter is to allow it to be overriden.
        """
        return {
            "discuss.call.history": [
                {
                    "duration_hour": self.channel_channel_group_1.call_history_ids.duration_hour,
                    "end_dt": False,
                    "has_recording": False,
                    "id": self.channel_channel_group_1.call_history_ids.id,
                },
            ],
            "discuss.channel": self._filter_channels_fields(
                self._expected_result_for_channel(self.channel_general, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_channel_public_1, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_channel_public_2, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_channel_group_1, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_channel_group_2, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_channel_group_4, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_chat_1, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_chat_2, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_chat_3, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_chat_4, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_group_1, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_livechat_1, last_message_fetched=True),
                self._expected_result_for_channel(self.channel_livechat_2, last_message_fetched=True),
            ),
            "discuss.channel.member": [
                self._res_for_member(self.channel_general, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_public_1, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_public_2, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_group_1, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_group_1, self.users[2].partner_id),
                self._res_for_member(self.channel_channel_group_2, self.users[0].partner_id),
                self._res_for_member(self.channel_channel_group_4, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_1, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_1, self.users[14].partner_id),
                self._res_for_member(self.channel_chat_2, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_2, self.users[15].partner_id),
                self._res_for_member(self.channel_chat_3, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_3, self.users[2].partner_id),
                self._res_for_member(self.channel_chat_4, self.users[0].partner_id),
                self._res_for_member(self.channel_chat_4, self.users[3].partner_id),
                self._res_for_member(self.channel_group_1, self.users[0].partner_id),
                self._res_for_member(self.channel_group_1, self.users[12].partner_id),
                self._res_for_member(self.channel_livechat_1, self.users[0].partner_id),
                self._res_for_member(self.channel_livechat_1, self.users[1].partner_id),
                self._res_for_member(self.channel_livechat_2, self.users[0].partner_id),
                self._res_for_member(self.channel_livechat_2, guest=True),
            ],
            "discuss.channel.rtc.session": [
                self._expected_result_for_rtc_session(self.channel_channel_group_1, self.users[2]),
            ],
            "im_livechat.channel": [
                self._expected_result_for_livechat_channel(),
            ],
            "im_livechat.channel.member.history": [
                *self._expected_result_for_livechat_member_history(self.channel_livechat_1),
                *self._expected_result_for_livechat_member_history(self.channel_livechat_2),
            ],
            "mail.guest": [
                self._expected_result_for_persona(guest=True),
            ],
            "mail.message": self._filter_messages_fields(
                self._expected_result_for_message(self.channel_general),
                self._expected_result_for_message(self.channel_channel_public_1),
                self._expected_result_for_message(self.channel_channel_public_2),
                self._expected_result_for_message(self.channel_channel_group_1),
                self._expected_result_for_message(self.channel_channel_group_2),
                self._expected_result_for_message(self.channel_channel_group_4),
                self._expected_result_for_message(self.channel_livechat_1),
                self._expected_result_for_message(self.channel_livechat_2),
            ),
            "mail.notification": [
                self._expected_result_for_notification(self.channel_channel_public_1),
            ],
            "mail.message.subtype": [
                {"description": False, "id": self.env.ref("mail.mt_note").id},
                {"description": False, "id": self.env.ref("mail.mt_comment").id},
                {"description": False, "id": self.env.ref("mail.mt_important_notification").id},
            ],
            "mail.thread": self._filter_threads_fields(
                self._expected_result_for_thread(self.channel_general),
                self._expected_result_for_thread(self.channel_channel_public_1),
                self._expected_result_for_thread(self.channel_channel_public_2),
                self._expected_result_for_thread(self.channel_channel_group_1),
                self._expected_result_for_thread(self.channel_channel_group_2),
                self._expected_result_for_thread(self.channel_channel_group_4),
                self._expected_result_for_thread(self.channel_livechat_1),
                self._expected_result_for_thread(self.channel_livechat_2),
            ),
            "res.country": [
                {"code": "IN", "id": self.env.ref("base.in").id, "name": "India"},
                {"code": "BE", "id": self.env.ref("base.be").id, "name": "Belgium"},
            ],
            "res.groups": [{"full_name": "Role / User", "id": self.env.ref("base.group_user").id}],
            "res.partner": self._filter_partners_fields(
                self._expected_result_for_persona(
                    self.users[0],
                    also_livechat=True,
                    also_notification=True,
                ),
                self._expected_result_for_persona(self.users[2]),
                self._expected_result_for_persona(self.users[14]),
                self._expected_result_for_persona(self.users[15]),
                self._expected_result_for_persona(self.users[3]),
                self._expected_result_for_persona(self.users[12]),
                self._expected_result_for_persona(self.users[1], also_livechat=True),
                self._expected_result_for_persona(self.user_root),
            ),
            "res.users": self._filter_users_fields(
                self._res_for_user(self.users[0]),
                self._res_for_user(self.users[2]),
                self._res_for_user(self.users[14]),
                self._res_for_user(self.users[15]),
                self._res_for_user(self.users[3]),
                self._res_for_user(self.users[12]),
                self._res_for_user(self.users[1], also_livechat=True),
                self._res_for_user(self.user_root),
            ),
            "hr.employee": [
                self._res_for_employee(self.users[0].employee_ids[0]),
                self._res_for_employee(self.users[2].employee_ids[0]),
                self._res_for_employee(self.users[14].employee_ids[0]),
                self._res_for_employee(self.users[15].employee_ids[0]),
                self._res_for_employee(self.users[3].employee_ids[0]),
                self._res_for_employee(self.users[12].employee_ids[0]),
                self._res_for_employee(self.users[1].employee_ids[0]),
            ],
        }

    def _expected_result_for_channel(self, channel, last_message_fetched=False):
        # only sent by the routes fetching the last message of the channels they add to the store
        last_message_fetched_res = {"last_message_fetched": True} if last_message_fetched else {}
        # sudo: bus.bus: reading non-sensitive last id
        bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
        member_0 = channel.with_user(self.users[0]).self_member_id
        member_2 = channel.with_user(self.users[2]).self_member_id
        member_12 = channel.with_user(self.users[12]).self_member_id
        last_interest_dt = fields.Datetime.to_string(channel.last_interest_dt)
        if channel == self.channel_general:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.user_root.id,
                "default_display_mode": False,
                "description": "A place to connect and exchange news with colleagues across the company.",
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": channel.group_ids.ids,
                "group_public_id": self.env.ref("base.group_user").id,
                "id": channel.id,
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": len(self.group_user.all_user_ids),
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "General",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_channel_public_1:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": [],
                "group_public_id": False,
                "id": channel.id,
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": 5,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 1,
                "name": "public channel 1",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_channel_public_2:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": [],
                "group_public_id": False,
                "id": channel.id,
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": 5,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "public channel 2",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_channel_group_1:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": [],
                "group_public_id": self.env.ref("base.group_user").id,
                "id": channel.id,
                "invited_member_ids": [["ADD", [member_0.id]]],
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": 5,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "group restricted channel 1",
                "parent_channel_id": False,
                # sudo: discuss.channel.rtc.session - reading a session in a test file
                "rtc_session_ids": [["ADD", [member_2.sudo().rtc_session_ids.id]]],
                "uuid": channel.uuid,
            }
        if channel == self.channel_channel_group_2:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": [],
                "group_public_id": self.env.ref("base.group_user").id,
                "id": channel.id,
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": 5,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "group restricted channel 2",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_channel_group_4:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "channel",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "group_ids": [],
                "group_public_id": self.env.ref("base.group_user").id,
                "id": channel.id,
                "is_editable": True,
                "is_readonly": False,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "group restricted channel 4 (muted)",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_group_1:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_name_member_ids": [member_0.id, member_12.id],
                "channel_type": "group",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "from_message_id": False,
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "",
                "parent_channel_id": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_chat_1:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "chat",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "member_indices": channel.member_indices,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "Ernest Employee, test14",
                "uuid": channel.uuid,
            }
        if channel == self.channel_chat_2:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "chat",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "member_indices": channel.member_indices,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "Ernest Employee, test15",
                "uuid": channel.uuid,
            }
        if channel == self.channel_chat_3:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "chat",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "member_indices": channel.member_indices,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "Ernest Employee, test2",
                "uuid": channel.uuid,
            }
        if channel == self.channel_chat_4:
            return {
                **last_message_fetched_res,
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "chat",
                "create_uid": self.env.user.id,
                "default_display_mode": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "member_count": 2,
                "member_indices": channel.member_indices,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "Ernest Employee, test3",
                "uuid": channel.uuid,
            }
        if channel == self.channel_livechat_1:
            return {
                **last_message_fetched_res,
                "ai_agent_id": False,
                "ai_session_ids": [],
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "livechat",
                "chatbot": False,
                "chatbot_current_step_id": False,
                "country_id": self.env.ref("base.in").id,
                "create_uid": self.users[1].id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "livechat_end_dt": False,
                "livechat_lang_id": self.channel_livechat_1.livechat_lang_id.id,
                "livechat_channel_has_agents": True,
                "livechat_channel_id": self.im_livechat_channel.id,
                "livechat_channel_member_history_ids": self.channel_livechat_1.livechat_channel_member_history_ids.ids,
                "livechat_note": False,
                "livechat_outcome": "no_answer",
                "livechat_status": "in_progress",
                "livechat_visitor_id": False,
                "livechat_expertise_ids": [],
                "livechat_looking_for_help_since_dt": False,
                "member_count": 2,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "test1 Ernest Employee",
                "requested_by_operator": False,
                "uuid": channel.uuid,
            }
        if channel == self.channel_livechat_2:
            return {
                **last_message_fetched_res,
                "ai_agent_id": False,
                "ai_session_ids": [],
                "avatar_128_access_token": channel._get_avatar_128_access_token(),
                "avatar_cache_key": channel.avatar_cache_key,
                "channel_type": "livechat",
                "chatbot": False,
                "chatbot_current_step_id": False,
                "country_id": self.env.ref("base.be").id,
                "create_uid": self.env.ref("base.public_user").id,
                "default_display_mode": False,
                "description": False,
                "discuss_category_id": False,
                "fetchChannelInfoState": "fetched",
                "id": channel.id,
                "is_editable": True,
                "last_interest_dt": last_interest_dt,
                "livechat_end_dt": False,
                "livechat_lang_id": self.channel_livechat_2.livechat_lang_id.id,
                "livechat_channel_has_agents": True,
                "livechat_channel_id": self.im_livechat_channel.id,
                "livechat_channel_member_history_ids": self.channel_livechat_2.livechat_channel_member_history_ids.ids,
                "livechat_note": False,
                "livechat_outcome": "no_answer",
                "livechat_status": "in_progress",
                "livechat_visitor_id": False,
                "livechat_expertise_ids": [],
                "livechat_looking_for_help_since_dt": False,
                "member_count": 2,
                "message_needaction_counter_bus_id": bus_last_id,
                "message_needaction_counter": 0,
                "name": "Visitor Ernest Employee",
                "requested_by_operator": False,
                "uuid": channel.uuid,
            }
        return {}

    def _res_for_member(self, channel, partner=None, guest=None):
        member_0 = channel.with_user(self.users[0]).self_member_id
        member_0_last_interest_dt = fields.Datetime.to_string(member_0.last_interest_dt)
        member_0_last_seen_dt = fields.Datetime.to_string(member_0.last_seen_dt)
        member_0_create_date = fields.Datetime.to_string(member_0.create_date)
        member_1 = channel.with_user(self.users[1]).self_member_id
        member_2 = channel.with_user(self.users[2]).self_member_id
        member_3 = channel.with_user(self.users[3]).self_member_id
        member_12 = channel.with_user(self.users[12]).self_member_id
        member_14 = channel.with_user(self.users[14]).self_member_id
        member_15 = channel.with_user(self.users[15]).self_member_id
        first_message = channel.message_ids.sorted(lambda message: message.id)[:1]
        last_message = channel._get_last_messages()
        last_message_of_partner_0 = self.env["mail.message"].search(
            Domain("author_id", "=", member_0.partner_id.id)
            & Domain("model", "=", "discuss.channel")
            & Domain("res_id", "=", channel.id),
            order="id desc",
            limit=1,
        )
        member_g = channel.channel_member_ids.filtered(lambda m: m.guest_id)
        guest = member_g.guest_id
        # sudo: bus.bus: reading non-sensitive last id
        bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
        if channel == self.channel_general and partner == self.users[0].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_public_1 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": last_message.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": last_message.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_public_2 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": last_message.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": last_message.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_group_1 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": last_message_of_partner_0.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": member_0.rtc_inviting_session_id.id,
                "seen_message_id": last_message_of_partner_0.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_group_1 and partner == self.users[2].partner_id:
            return {
                "id": member_2.id,
                "partner_id": self.users[2].partner_id.id,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_group_2 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": last_message.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": last_message.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_group_4 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": "9999-12-31 23:59:59",
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": first_message.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": first_message.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_channel_group_4 and partner == self.users[2].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_channel_name": False,
                "custom_notifications": False,
                "fetched_message_id": first_message.id,
                "id": member_2.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": "9999-12-31 23:59:59",
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": first_message.id + 1,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": first_message.id,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_group_1 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_group_1 and partner == self.users[12].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_12.create_date),
                "last_seen_dt": False,
                "id": member_12.id,
                "invitation_sent_dt": False,
                "partner_id": self.users[12].partner_id.id,
                "seen_message_id": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_1 and partner == self.users[0].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_1 and partner == self.users[14].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_14.create_date),
                "last_seen_dt": False,
                "id": member_14.id,
                "invitation_sent_dt": False,
                "partner_id": self.users[14].partner_id.id,
                "seen_message_id": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_2 and partner == self.users[0].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_2 and partner == self.users[15].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_15.create_date),
                "last_seen_dt": False,
                "id": member_15.id,
                "invitation_sent_dt": False,
                "partner_id": self.users[15].partner_id.id,
                "seen_message_id": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_3 and partner == self.users[0].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "invitation_sent_dt": False,
                "is_favorite": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_3 and partner == self.users[2].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_2.create_date),
                "last_seen_dt": False,
                "id": member_2.id,
                "invitation_sent_dt": False,
                "partner_id": self.users[2].partner_id.id,
                "seen_message_id": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_4 and partner == self.users[0].partner_id:
            return {
                "channel_role": False,
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 0,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_chat_4 and partner == self.users[3].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_3.create_date),
                "last_seen_dt": False,
                "id": member_3.id,
                "invitation_sent_dt": False,
                "partner_id": self.users[3].partner_id.id,
                "seen_message_id": False,
                "channel_id": channel.id,
            }
        if channel == self.channel_livechat_1 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "livechat_member_type": "agent",
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": fields.Datetime.to_string(member_0.unpin_dt),
                "channel_id": channel.id,
            }
        if channel == self.channel_livechat_1 and partner == self.users[1].partner_id:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_1.create_date),
                "last_seen_dt": fields.Datetime.to_string(member_1.last_seen_dt),
                "id": member_1.id,
                "invitation_sent_dt": False,
                "livechat_member_type": "visitor",
                "partner_id": self.users[1].partner_id.id,
                "seen_message_id": last_message.id,
                "channel_id": channel.id,
            }
        if channel == self.channel_livechat_2 and partner == self.users[0].partner_id:
            return {
                "channel_role": "owner",
                "create_date": member_0_create_date,
                "custom_notifications": False,
                "id": member_0.id,
                "is_favorite": False,
                "invitation_sent_dt": False,
                "livechat_member_type": "agent",
                "last_interest_dt": member_0_last_interest_dt,
                "message_unread_counter": 1,
                "message_unread_counter_bus_id": bus_last_id,
                "mute_until_dt": False,
                "last_seen_dt": member_0_last_seen_dt,
                "new_message_separator": 0,
                "partner_id": self.users[0].partner_id.id,
                "rtc_inviting_session_id": False,
                "seen_message_id": False,
                "unpin_dt": fields.Datetime.to_string(member_0.unpin_dt),
                "channel_id": channel.id,
            }
        if channel == self.channel_livechat_2 and guest:
            return {
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member_g.create_date),
                "last_seen_dt": fields.Datetime.to_string(member_g.last_seen_dt),
                "id": member_g.id,
                "invitation_sent_dt": False,
                "livechat_member_type": "visitor",
                "guest_id": guest.id,
                "seen_message_id": last_message.id,
                "channel_id": channel.id,
            }
        public_1_users = self.users[2] + self.users[3] + self.users[4] + self.users[8]
        if channel == self.channel_channel_public_1 and partner in public_1_users.partner_id:
            member = channel.channel_member_ids.filtered(lambda m: m.partner_id == partner)
            return {
                "channel_id": channel.id,
                "channel_role": False,
                "create_date": fields.Datetime.to_string(member.create_date),
                "id": member.id,
                "invitation_sent_dt": False,
                "last_seen_dt": False,
                "partner_id": partner.id,
                "seen_message_id": False,
            }
        return {}

    def _expected_result_for_livechat_channel(self):
        return {"id": self.im_livechat_channel.id, "name": "support"}

    def _expected_result_for_livechat_member_history(self, channel):
        member_0 = channel.with_user(self.users[0]).self_member_id
        member_1 = channel.with_user(self.users[1]).self_member_id
        member_g = channel.channel_member_ids.filtered(lambda m: m.guest_id == self.guest)
        histories = channel.livechat_channel_member_history_ids
        if channel == self.channel_livechat_1:
            return [
                {
                    "channel_id": channel.id,
                    "id": histories.filtered(lambda h: h.livechat_member_type == "agent").id,
                    "livechat_member_type": "agent",
                    "partner_id": self.users[0].partner_id.id,
                    "member_id": member_0.id,
                },
                {
                    "channel_id": channel.id,
                    "id": histories.filtered(lambda h: h.livechat_member_type == "visitor").id,
                    "livechat_member_type": "visitor",
                    "partner_id": self.users[1].partner_id.id,
                    "member_id": member_1.id,
                },
            ]
        if channel == self.channel_livechat_2:
            return [
                {
                    "channel_id": channel.id,
                    "id": histories.filtered(lambda h: h.livechat_member_type == "agent").id,
                    "livechat_member_type": "agent",
                    "partner_id": self.users[0].partner_id.id,
                    "member_id": member_0.id,
                },
                {
                    "channel_id": channel.id,
                    "guest_id": self.guest.id,
                    "id": histories.filtered(lambda h: h.livechat_member_type == "visitor").id,
                    "livechat_member_type": "visitor",
                    "member_id": member_g.id,
                },
            ]
        return []

    def _expected_result_for_message(self, channel):
        last_message = channel._get_last_messages()
        create_date = fields.Datetime.to_string(last_message.create_date)
        date = fields.Datetime.to_string(last_message.date)
        write_date = fields.Datetime.to_string(last_message.write_date)
        user_0 = self.users[0]
        user_1 = self.users[1]
        user_2 = self.users[2]
        member_g = channel.channel_member_ids.filtered(lambda m: m.guest_id)
        guest = member_g.guest_id
        if channel == self.channel_general:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_0.partner_id.id,
                "body": ["markup", "<p>test</p>"],
                "create_date": create_date,
                "date": date,
                "default_subject": "General",
                "email_from": '"Ernest Employee" <e.e@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "comment",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": self._expected_result_for_message_reactions(last_message),
                "record_name": "General",
                "reply_to": '"Ernest Employee" <catchall.test@test.mycompany.com>',
                "res_id": self.channel_general.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_note").id,
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "write_date": write_date,
            }
        if channel == self.channel_channel_public_1:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_2.partner_id.id,
                "body": ["markup", "<p>test</p>"],
                "create_date": create_date,
                "date": date,
                "default_subject": "public channel 1",
                "email_from": '"test2" <test2@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "comment",
                "model": "discuss.channel",
                "needaction": True,
                "needaction_done": False,
                "notification_ids": [last_message.notification_ids.id],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [self.users[0].partner_id.id],
                "pinned_at": False,
                "rating_id": False,
                "reactions": self._expected_result_for_message_reactions(last_message),
                "record_name": "public channel 1",
                "res_id": channel.id,
                "reply_to": '"test2" <catchall.test@test.mycompany.com>',
                "scheduledDatetime": False,
                "is_bookmarked": True,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_note").id,
                "write_date": write_date,
            }
        if channel == self.channel_channel_public_2:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_0.partner_id.id,
                "body": [
                    "markup",
                    '<div class="o_mail_notification">created this channel.</div>',
                ],
                "create_date": create_date,
                "date": date,
                "default_subject": "public channel 2",
                "email_from": '"Ernest Employee" <e.e@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "notification",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "public channel 2",
                "reply_to": '"Ernest Employee" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_comment").id,
                "write_date": write_date,
            }
        if channel == self.channel_channel_group_1:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": self.user_root.partner_id.id,
                "body": [
                    "markup",
                    f'<div data-oe-type="call" class="o_mail_notification">{self.user_root.partner_id.name} started a call</div>',
                ],
                "call_history_ids": [channel.call_history_ids[0].id],
                "create_date": create_date,
                "date": date,
                "default_subject": "group restricted channel 1",
                "email_from": '"OdooBot" <odoobot@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "notification",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "group restricted channel 1",
                "reply_to": '"OdooBot" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_important_notification").id,
                "write_date": write_date,
            }
        if channel == self.channel_channel_group_2:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_0.partner_id.id,
                "body": [
                    "markup",
                    '<div class="o_mail_notification">created this channel.</div>',
                ],
                "create_date": create_date,
                "date": date,
                "default_subject": "group restricted channel 2",
                "email_from": '"Ernest Employee" <e.e@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "notification",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "group restricted channel 2",
                "reply_to": '"Ernest Employee" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_comment").id,
                "write_date": write_date,
            }
        if channel == self.channel_channel_group_4:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_2.partner_id.id,
                "body": ["markup", "<p>muted_channel's message</p>"],
                "create_date": create_date,
                "date": date,
                "default_subject": "group restricted channel 4 (muted)",
                "email_from": '"test2" <test2@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "is_bookmarked": False,
                "linkedSubChannel": False,
                "message_link_preview_ids": [],
                "message_type": "comment",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "group restricted channel 4 (muted)",
                "reply_to": '"test2" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_note").id,
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "write_date": write_date,
            }
        if channel == self.channel_livechat_1:
            return {
                "attachment_ids": [],
                "author_guest_id": False,
                "author_id": user_1.partner_id.id,
                "body": ["markup", "<p>test</p>"],
                "create_date": create_date,
                "date": date,
                "default_subject": "test1 Ernest Employee",
                "email_from": '"test1" <test1@example.com>',
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "message_link_preview_ids": [],
                "message_type": "comment",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "test1 Ernest Employee",
                "reply_to": '"test1" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_note").id,
                "write_date": write_date,
            }
        if channel == self.channel_livechat_2:
            return {
                "attachment_ids": [],
                "author_guest_id": guest.id,
                "author_id": False,
                "body": ["markup", "<p>test</p>"],
                "create_date": create_date,
                "date": date,
                "default_subject": "Visitor Ernest Employee",
                "email_from": False,
                "id": last_message.id,
                "incoming_email_cc": False,
                "incoming_email_to": False,
                "message_link_preview_ids": [],
                "message_type": "comment",
                "model": "discuss.channel",
                "needaction": False,
                "needaction_done": False,
                "notification_ids": [],
                "thread": {"id": channel.id, "model": "discuss.channel"},
                "parent_id": False,
                "partner_ids": [],
                "pinned_at": False,
                "rating_id": False,
                "reactions": [],
                "record_name": "Visitor Ernest Employee",
                "reply_to": '"Public user" <catchall.test@test.mycompany.com>',
                "res_id": channel.id,
                "scheduledDatetime": False,
                "is_bookmarked": False,
                "subject": False,
                "subtype_id": self.env.ref("mail.mt_comment").id,
                "write_date": write_date,
            }
        return {}

    def _expected_result_for_message_reactions(self, message):
        partner_0 = self.users[0].partner_id.id
        partner_1 = self.users[1].partner_id.id
        partner_2 = self.users[2].partner_id.id
        reactions_0 = message.sudo().reaction_ids.filtered(lambda r: r.content == "👍")
        reactions_1 = message.sudo().reaction_ids.filtered(lambda r: r.content == "😁")
        reactions_2 = message.sudo().reaction_ids.filtered(lambda r: r.content == "😊")
        reactions_3 = message.sudo().reaction_ids.filtered(lambda r: r.content == "😏")
        if message == self.message_1:
            return [
                {
                    "content": "👍",
                    "count": 1,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_2],
                    "sequence": min(reactions_0.ids),
                },
                {
                    "content": "😁",
                    "count": 2,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_2, partner_1],
                    "sequence": min(reactions_1.ids),
                },
                {
                    "content": "😊",
                    "count": 3,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_2, partner_1, partner_0],
                    "sequence": min(reactions_2.ids),
                },
            ]
        if message == self.message_0:
            return [
                {
                    "content": "😁",
                    "count": 1,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_2],
                    "sequence": min(reactions_1.ids),
                },
                {
                    "content": "😊",
                    "count": 3,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_2, partner_1, partner_0],
                    "sequence": min(reactions_2.ids),
                },
                {
                    "content": "😏",
                    "count": 2,
                    "guests": [],
                    "message": message.id,
                    "partners": [partner_1, partner_0],
                    "sequence": min(reactions_3.ids),
                },
            ]
        return []

    def _expected_result_for_notification(self, channel):
        last_message = channel._get_last_messages()
        if channel == self.channel_channel_public_1:
            return {
                "mail_email_address": False,
                "failure_type": False,
                "id": last_message.notification_ids.id,
                "mail_message_id": last_message.id,
                "notification_status": "sent",
                "notification_type": "inbox",
                "res_partner_id": self.users[0].partner_id.id,
            }
        return {}

    def _expected_result_for_persona(
        self,
        user=None,
        guest=None,
        only_inviting=False,
        also_livechat=False,
        also_notification=False,
    ):
        if user == self.users[0]:
            res = {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email_normalized": "e.e@example.com",
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": "Ernest Employee",
                "partner_share": False,
                "tz": "Europe/Brussels",
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
            if also_livechat:
                res.update(
                    {
                        "country_id": False,
                        "is_public": False,
                        "user_livechat_username": False,
                    }
                )
            if also_notification:
                res["name"] = "Ernest Employee"
            return res
        if user == self.users[1]:
            res = {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "country_id": self.env.ref("base.in").id,
                "id": user.partner_id.id,
                "is_company": False,
                "is_public": False,
                "main_user_id": user.id,
                "name": "test1",
                "mention_token": user.partner_id._get_mention_token(),
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
            if also_livechat:
                res["user_livechat_username"] = False
                res["email_normalized"] = user.email_normalized
            return res
        if user == self.users[2]:
            if only_inviting:
                return {
                    "agent_ids": [],
                    "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                    "id": user.partner_id.id,
                    "name": "test2",
                    "mention_token": user.partner_id._get_mention_token(),
                    "user_ids": user.ids,
                    "write_date": fields.Datetime.to_string(user.partner_id.write_date),
                }
            return {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email_normalized": "test2@example.com",
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": "test2",
                "partner_share": False,
                "tz": False,
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if user in (self.users[3], self.users[4], self.users[8]):
            return {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email": False,
                "email_normalized": False,
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": user.name,
                "partner_share": False,
                "tz": False,
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if user == self.users[12]:
            return {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email": False,
                "email_normalized": False,
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": "test12",
                "partner_share": False,
                "tz": False,
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if user == self.users[14]:
            return {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email": False,
                "email_normalized": False,
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": "test14",
                "partner_share": False,
                "tz": False,
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if user == self.users[15]:
            return {
                "active": True,
                "agent_ids": [],
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "email": False,
                "email_normalized": False,
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "mention_token": user.partner_id._get_mention_token(),
                "name": "test15",
                "partner_share": False,
                "tz": False,
                "user_ids": user.ids,
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if user == self.user_root:
            return {
                "avatar_128_access_token": user.partner_id._get_avatar_128_access_token(),
                "id": user.partner_id.id,
                "is_company": False,
                "main_user_id": user.id,
                "name": "OdooBot",
                "write_date": fields.Datetime.to_string(user.partner_id.write_date),
            }
        if guest:
            return {
                "avatar_128_access_token": self.guest._get_avatar_128_access_token(),
                "country_id": self.guest.country_id.id,
                "id": self.guest.id,
                "im_status": "offline",
                "im_status_access_token": self.guest._get_im_status_access_token(),
                "name": "Visitor",
                "offline_since": False,
                "write_date": fields.Datetime.to_string(self.guest.write_date),
            }
        return {}

    def _expected_result_for_rtc_session(self, channel, user):
        member_2 = channel.with_user(self.users[2]).self_member_id
        if channel == self.channel_channel_group_1 and user == self.users[2]:
            return {
                # sudo: discuss.channel.rtc.session - reading a session in a test file
                "channel_member_id": member_2.id,
                "id": member_2.sudo().rtc_session_ids.id,
                "is_camera_on": False,
                "is_deaf": False,
                "is_screen_sharing_on": False,
                "is_muted": False,
            }
        return {}

    def _expected_result_for_thread(self, channel):
        common_data = {
            "has_mail_thread": False,
            "id": channel.id,
            "model": "discuss.channel",
            "rating_avg": 0.0,
            "rating_count": 0,
        }
        if channel == self.channel_general:
            return {**common_data, "display_name": "General"}
        if channel == self.channel_channel_public_1:
            return {**common_data, "display_name": "public channel 1"}
        if channel == self.channel_channel_public_2:
            return {**common_data, "display_name": "public channel 2"}
        if channel == self.channel_channel_group_1:
            return {**common_data, "display_name": "group restricted channel 1"}
        if channel == self.channel_channel_group_2:
            return {**common_data, "display_name": "group restricted channel 2"}
        if channel == self.channel_channel_group_4:
            return {**common_data, "display_name": "group restricted channel 4 (muted)"}
        if channel == self.channel_livechat_1:
            return {**common_data, "display_name": "test1 Ernest Employee"}
        if channel == self.channel_livechat_2:
            return {**common_data, "display_name": "Visitor Ernest Employee"}
        return {}

    def _res_for_user(self, user, only_inviting=False, also_livechat=False):
        partner = user.partner_id
        if user == self.users[0]:
            return {
                "all_employee_ids": user.employee_ids.ids,
                "active": True,
                "id": user.id,
                "im_status": "online",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user == self.users[1]:
            res = {
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
            }
            if also_livechat:
                res["offline_since"] = False
            return res
        if user == self.users[2]:
            if only_inviting:
                return {
                    "all_employee_ids": user.employee_ids.ids,
                    "id": user.id,
                    "im_status": "offline",
                    "im_status_access_token": user._get_im_status_access_token(),
                    "is_in_call": True,
                    "is_in_meeting": False,
                    "should_display_in_call_im_status": False,
                    "partner_id": partner.id,
                }
            return {
                "active": True,
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": True,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user in (self.users[3], self.users[4], self.users[8]):
            return {
                "active": True,
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user == self.users[12]:
            return {
                "active": True,
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user == self.users[14]:
            return {
                "active": True,
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user == self.users[15]:
            return {
                "active": True,
                "all_employee_ids": user.employee_ids.ids,
                "id": user.id,
                "im_status": "offline",
                "im_status_access_token": user._get_im_status_access_token(),
                "is_in_call": False,
                "is_in_meeting": False,
                "should_display_in_call_im_status": False,
                "partner_id": partner.id,
                "share": False,
                "status_message": False,
            }
        if user == self.user_root:
            return {
                "id": user.id,
                "partner_id": partner.id,
                "share": False,
            }
        return {}

    def _res_for_employee(self, employee):
        return {
            "active": employee.active,
            "company_id": employee.company_id.id,
            "id": employee.id,
            "is_absent": False,
            "is_off_hours": True,
            "is_on_public_holiday": False,
            "leave_date_to": False,
            "user_id": employee.user_id.id,
            "work_location_type": False,
        }
