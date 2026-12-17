declare module "models" {
    export interface Rating {
        publisher_comment: string|undefined;
        publisher_datetime: import("luxon").DateTime|false|undefined;
        publisher_id: ResPartner;
        publisherDateText: string|false|undefined;
        publisherDatetimeMedium: string|false|undefined;
    }
    export interface ResPartner {
        is_user_publisher: boolean|undefined;
    }
    export interface Thread {
        ratingChatter: boolean;
        reviewChatter: boolean;
        selectedRating: false|number;
    }
}
