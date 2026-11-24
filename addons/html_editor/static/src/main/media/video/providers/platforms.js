import { Youtube } from "@html_editor/main/media/video/providers/youtube";
import { Dailymotion } from "@html_editor/main/media/video/providers/dailymotion";
import { Vimeo } from "@html_editor/main/media/video/providers/vimeo";
import { GDriveVideo } from "@html_editor/main/media/video/providers/gdrive_video";
import { Instagram } from "@html_editor/main/media/video/providers/instagram";
import { Facebook } from "@html_editor/main/media/video/providers/facebook";
import { Twitch } from "@html_editor/main/media/video/providers/twitch";
import { Loom } from "@html_editor/main/media/video/providers/loom";

export const PLATFORMS = {
    youtube: Youtube,
    instagram: Instagram,
    facebook: Facebook,
    gDrive: GDriveVideo,
    dailymotion: Dailymotion,
    vimeo: Vimeo,
    twitch: Twitch,
    loom: Loom,
};
