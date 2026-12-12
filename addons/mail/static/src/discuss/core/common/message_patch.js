import { Message } from "@mail/core/common/message";
import { MessageForwarded } from "@mail/discuss/core/common/message_forwarded";
import { MessageSeenIndicator } from "@mail/discuss/core/common/message_seen_indicator";

Message.components = { ...Message.components, MessageForwarded, MessageSeenIndicator };
