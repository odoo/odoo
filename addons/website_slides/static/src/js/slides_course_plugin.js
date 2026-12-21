import { EventBus, markup, Plugin, usePlugin } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";

export class WebsiteSlidesPlugin extends Plugin {
    data = {
        slides: [],
        // current slide
        slide: {
            id: undefined,
            name: undefined,
            category: undefined,
            hasQuestion: false,
            canSelfMarkCompleted: undefined,
            canSelfMarkUncompleted: undefined,
            completed: undefined,
            hasNext: undefined,
            nextSlideUrl: undefined,
            uncompletedIcon: undefined,
            // fullscreen only fields
            htmlContent: undefined,
            embedUrl: undefined,
            embedCode: undefined,
            isQuiz: false,
            autoSetDone: undefined,
            videoSourceType: undefined,
            canAccess: undefined,
            slug: undefined,
            websiteShareUrl: undefined,
            emailSharing: undefined,
        },
        quiz: {
            answers: [],
            sessionAnswers: [],
            questions: [],
            questionCount: undefined,
            attemptsCount: undefined,
            karmaGain: undefined,
            karmaWon: undefined,
            karmaMax: undefined,
            desciption: undefined,
            descriptionSafe: undefined,
            slideResources: [],
            rankProgress: undefined,
        },
        channel: {
            id: undefined,
            enroll: undefined,
            canUpload: undefined,
            inviteHash: undefined,
            invitePartnerId: undefined,
            invitePreview: undefined,
            isMember: undefined,
            isMemberOrInvited: undefined,
            completion: undefined,
            requestedAccess: undefined,
        },
    };
    bus = new EventBus();
    #quizCache = {};
    #beforeJoin = async () => {};
    #afterJoin = async () => document.location.reload();
    #afterTogglingCompletion = () => {};
    #collapseNextCategoryCallback = () => {};

    #filter(object) {
        for (const key of Object.keys(object)) {
            if (object[key] === undefined) {
                delete object[key];
            }
        }
        return object;
    }

    setSlides(slides) {
        this.data.slides.length = 0;
        this.data.slides.push(...slides);
    }

    setChannel(channel) {
        Object.assign(this.data.channel, this.#filter(channel));
    }

    setSlide(slide, removeOld = false) {
        const data = this.data;
        // update corresponding slide stored in data.slides
        if (slide.id !== data.slide.id || slide.isQuiz !== data.slide.isQuiz) {
            const index = data.slides.findIndex(
                (slide) => slide.id === data.slide.id && slide.isQuiz === data.slide.isQuiz
            );
            if (index !== -1) {
                Object.assign(data.slides[index], data.slide);
            }
        }
        if (removeOld) {
            for (const key of Object.keys(data.slide)) {
                delete data.slide[key];
            }
        }
        Object.assign(data.slide, this.#filter(slide));
    }

    setQuiz(quiz, removeOld = false) {
        const data = this.data;
        if (removeOld) {
            for (const key of Object.keys(data.quiz)) {
                delete data.quiz[key];
            }
        }
        Object.assign(data.quiz, this.#filter(quiz));
        this.#quizCache[data.slide.id] = structuredClone(data.quiz);
    }

    registerBeforeJoin(f) {
        this.#beforeJoin = f;
    }

    registerAfterJoin(f) {
        this.#afterJoin = f;
    }

    registerAfterTogglingCompletion(f) {
        this.#afterTogglingCompletion = f;
    }

    registerCollapseNextCategoryCallback(f) {
        this.#collapseNextCategoryCallback = f;
    }

    async joinChannel(channelId) {
        const data = await rpc("/slides/channel/join", { channel_id: channelId });
        if (!data.error) {
            await this.#afterJoin();
        }
        return data;
    }

    beforeJoin() {
        return this.#beforeJoin();
    }

    afterJoin() {
        return this.#afterJoin();
    }

    async fetchQuiz(force = false) {
        const data = this.data;
        const quiz = this.#quizCache[data.slide.id];
        if (quiz && !force) {
            Object.assign(data.quiz, quiz);
        } else {
            const quizData = await rpc("/slides/slide/quiz/get", {
                slide_id: data.slide.id,
            });
            Object.assign(data.quiz, {
                sessionAnswers: quizData.session_answers || [],
                description: quizData.description || "",
                questions: quizData.slide_questions || [],
                questionCount: quizData.slide_questions.length,
                attemptsCount: quizData.quiz_attempts_count || 0,
                karmaGain: quizData.quiz_karma_gain || 0,
                karmaWon: quizData.quiz_karma_won || 0,
                karmaMax: quizData.quiz_karma_max || 0,
                slideResources: quizData.slide_resource_ids || [],
            });
        }
        data.quiz.descriptionSafe = markup(data.quiz.description || "");
        this.#quizCache[data.slide.id] = structuredClone(data.quiz);
        data.slide.hasQuestion = data.quiz.questionCount > 0;
    }

    async toggleCompletion(slide, completed = true) {
        const data = this.data;
        if (
            !!slide.completed === !!completed ||
            !data.channel.isMember ||
            (completed && !slide.canSelfMarkCompleted) ||
            (!completed && !slide.canSelfMarkUncompleted)
        ) {
            // no useless RPC call
            return false;
        }
        const res = await rpc(`/slides/slide/${completed ? "set_completed" : "set_uncompleted"}`, {
            slide_id: slide.id,
        });
        data.channel.completion = res.channel_completion;
        if (slide.id === data.slide.id) {
            data.slide.completed = completed;
        }
        for (const s of data.slides) {
            if (s.id !== slide.id) {
                continue;
            }
            s.completed = completed;
        }
        slide.completed = completed;

        this.#afterTogglingCompletion(slide);
        if (res.next_category_id) {
            this.#collapseNextCategoryCallback(res.next_category_id);
        }
    }
}

services.add(WebsiteSlidesPlugin);

/**
 * ----------------------------------------------------------------------------
 * @todo owl3 migration
 * Temporary - to remove when all uses of the "website_slides" service are
 * removed
 * ----------------------------------------------------------------------------
 */
registry.category("services").add("website_slides", {
    start() {
        return usePlugin(WebsiteSlidesPlugin);
    },
});
