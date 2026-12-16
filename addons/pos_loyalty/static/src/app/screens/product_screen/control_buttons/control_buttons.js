import { computed, usePlugin } from "@odoo/owl";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { _t } from "@web/core/l10n/translation";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { patch } from "@web/core/utils/patch";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";

patch(ControlButtons.prototype, {
    setup() {
        super.setup(...arguments);
        this.numberBuffer = usePlugin(PosNumberBufferPlugin);
        this.nbrRewards = computed(() => this.getPotentialRewards().length);
    },
    _getEWalletPrograms() {
        return this.pos.models["loyalty.program"].filter((p) => p.program_type == "ewallet");
    },
    async onClickWalletRefund() {
        const order = this.pos.getOrder();
        const eWalletPrograms = this._getEWalletPrograms();
        const orderTotal = order.priceIncl;
        if (eWalletPrograms.length === 0) {
            this.dialog.add(AlertDialog, {
                title: _t("No valid eWallet found"),
                body: _t("Please select a customer and a valid eWallet."),
            });
            return;
        }
        let program = eWalletPrograms[0];
        if (eWalletPrograms.length > 1) {
            program = await makeAwaitable(this.dialog, SelectionPopup, {
                title: _t("Refund with eWallet"),
                list: eWalletPrograms.map((p) => ({ id: p.id, item: p, label: p.name })),
            });
            if (!program) {
                return;
            }
        }
        const triggerProducts = program.trigger_product_ids.filter(
            (product) => product.product_tmpl_id?.canBeDisplayed
        );
        if (triggerProducts.length === 0) {
            this.dialog.add(AlertDialog, {
                title: _t("No valid eWallet found"),
                body: _t("This eWallet has no product available to refund to."),
            });
            return;
        }
        let triggerProduct = triggerProducts[0];
        if (triggerProducts.length > 1) {
            triggerProduct = await makeAwaitable(this.dialog, SelectionPopup, {
                title: _t("Select a product"),
                list: triggerProducts.map((product) => ({
                    id: product.id,
                    item: product,
                    label: product.display_name,
                })),
            });
            if (!triggerProduct) {
                return;
            }
        }
        await this.pos.addLineToCurrentOrder(
            {
                product_id: triggerProduct,
                product_tmpl_id: triggerProduct.product_tmpl_id,
                qty: 1,
                price_unit: -orderTotal,
            },
            { paymentProgram: program }
        );
    },
    async clickPromoCode() {
        const order = this.pos.getOrder();
        this.dialog.add(TextInputPopup, {
            title: _t("Enter Code"),
            placeholder: _t("Discount code"),
            size: "md",
            removeNewLines: true,
            getPayload: async (code) => {
                code = code.trim();
                if (code === "") {
                    return;
                }
                const loadError = await this.pos.loadCode(code);
                if (loadError) {
                    this.notification.add(loadError, { type: "danger" });
                    return;
                }
                await this.pos.applyCode(code);
                order.recomputeRewards();
            },
        });
    },

    getPotentialRewards() {
        const order = this.pos.getOrder();
        const rewards = order ? order.availableRewards : [];
        const result = {};
        const discountRewards = rewards.filter((reward) => reward.reward.reward_type == "discount");
        const freeProductRewards = rewards.filter(
            (reward) => reward.reward.reward_type == "product"
        );
        const avaiRewards = [
            ...discountRewards,
            ...freeProductRewards, // Free product rewards at the end of array to prioritize them
        ];

        for (const reward of avaiRewards) {
            result[reward.reward.id] = reward;
        }

        return Object.values(result);
    },
    async clickRewards() {
        const order = this.pos.getOrder();
        const rewards = this.getPotentialRewards();
        if (rewards.length >= 1) {
            const rewardsList = rewards.map((reward) => ({
                id: reward.reward.id,
                label: reward.reward.program_id.name,
                description: `Add "${reward.reward.description}"`,
                item: reward,
            }));
            this.dialog.add(SelectionPopup, {
                title: _t("Available rewards"),
                list: rewardsList,
                getPayload: async (selectedReward) => {
                    const reward = selectedReward.reward;
                    const programId = reward.program_id?.id;
                    if (order.disabled_program_ids.includes(programId)) {
                        order.disabled_program_ids = order.disabled_program_ids.filter(
                            (id) => id !== programId
                        );
                        if (order.appliedPrograms.some((program) => program.id === programId)) {
                            order.recomputeRewards();
                            if (order._selectRewardLine(reward)) {
                                this.numberBuffer.reset();
                            }
                            return;
                        }
                    }

                    let reward_product_id;

                    if (reward.multi_product) {
                        reward_product_id = await makeAwaitable(this.dialog, SelectionPopup, {
                            title: _t("Please select a product for this reward"),
                            list: reward.reward_product_ids.map((product) => ({
                                id: product.id,
                                item: product,
                                label: product.display_name,
                            })),
                        });
                        if (!reward_product_id) {
                            return;
                        }
                    }

                    order.active_rewards.push({ reward_id: reward.id, reward_product_id });
                    order.recomputeRewards();
                    if (order._selectRewardLine(reward)) {
                        this.numberBuffer.reset();
                    }
                },
            });
        }
    },
});
