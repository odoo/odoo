import {
    clickOnEditAndWaitEditMode,
    clickOnSave,
    clickOnSnippet,
    insertSnippet,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";


registerWebsitePreviewTour(
    "snippet_social_media",
    {
        edition: true,
    },
    () => [
        ...insertSnippet({ id: "s_social_media", name: "Social Media" }),
        ...clickOnSnippet({ id: "s_social_media", name: "Social Media" }),
        {
            content: "Check that the links are prefilled from the company",
            trigger:
                ":iframe .s_social_media" +
                ":has(a:eq(0)[href='https://www.facebook.com/Odoo'])" +
                ":has(a:eq(7)[href='https://discord.com/servers/discord-town-hall-169256939211980800'])",
        },
        {
            content: "Click on Add New Social Network",
            trigger:
                "div[data-container-title='Social Media'] button[data-action-id='addSocialMediaLink']",
            run: "click",
        },
        {
            content: "Set a link for which there is no icon to propose",
            trigger: `.o_social_media_list tr:eq(8):has(div[data-action-id="editSocialMediaLink"]) input`,
            run: "edit https://whatever.it/1EdSw9X && click body",
        },
        {
            content: "Ensure the custom link is set with the default icon",
            trigger:
                ":iframe .s_social_media:has(a:eq(8)[href='https://whatever.it/1EdSw9X']:has(i[data-icon='edit']))",
        },
        {
            content: "Change url of the DB instagram link",
            trigger: ".o_social_media_list tr:eq(4) input",
            run: "edit https://instagram.com/odoo.official/ && click body",
        },
        {
            content: "Ensure the instagram link is changed",
            trigger: ":iframe .s_social_media:has(a:eq(4)[href='https://instagram.com/odoo.official/'])",
        },
        ...clickOnSave(),
        ...clickOnEditAndWaitEditMode(),
        {
            content: "Check that the links were saved",
            trigger:
                ":iframe .s_social_media" +
                ":has(a:eq(0)[href='https://www.facebook.com/Odoo'])" +
                ":has(a:eq(1)[href='https://twitter.com/Odoo'])" +
                ":has(a:eq(2)[href='https://www.linkedin.com/company/odoo'])" +
                ":has(a:eq(3)[href='https://www.youtube.com/user/OpenERPonline'])" +
                ":has(a:eq(4)[href='https://instagram.com/odoo.official/'])" +
                ":has(a:eq(5)[href='https://github.com/odoo'])" +
                ":has(a:eq(6)[href='https://www.tiktok.com/@odoo'])" +
                ":has(a:eq(7)[href='https://discord.com/servers/discord-town-hall-169256939211980800'])" +
                ":has(a:eq(8)[href='https://whatever.it/1EdSw9X']:has(i[data-icon='edit']))",
        },
        ...clickOnSnippet({ id: "s_social_media", name: "Social Media" }),
        {
            content: "Check if we can still change custom icons",
            trigger: ':iframe .s_social_media a[href="https://whatever.it/1EdSw9X"] i[data-icon="edit"]',
            run: "dblclick",
        },
        {
            content: "Select a new icon",
            trigger: ".o_select_media_dialog [data-icon='favorite']",
            run: "click",
        },
        {
            content: "Check that the custom icon was changed",
            trigger:
                ':iframe .s_social_media a[href="https://whatever.it/1EdSw9X"] i[data-icon="favorite"]',
        },
    ]
);
