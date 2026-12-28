import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { Component, markup, t, useProps } from "@odoo/owl";

export class SlideQuizFinishDialog extends Component {
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        hasNext: t.boolean(),
        onClickNext: t.function(),
        quiz: t.object(),
        userId: t.number(),
    });
    static template = "website_slides.SlideQuizFinishDialog";

    setup() {
        super.setup();
        const { karmaWon, rankProgress } = this.props.quiz;
        const { karma, upper_bound } = rankProgress.new_rank;
        this.title = rankProgress.level_up ? _t("Level up!") : _t("Amazing!");
        this.result = karmaWon
            ? _t(
                  "You passed the quiz and earned %s.",
                  markup`<b class="text-body">${karmaWon} XP</b>`
              )
            : _t("You passed the quiz.");
        this.remainingKarma =
            upper_bound > karma && _t("%s XP to the next rank", upper_bound - karma);
    }

    //--------------------------------
    // Handler
    //--------------------------------

    onClickNext() {
        this.props.onClickNext();
        this.props.close();
    }
}
