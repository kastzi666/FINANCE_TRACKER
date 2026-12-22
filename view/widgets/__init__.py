"""Reusable CustomTkinter widget library re-exporting controls and dialogs consumed by views."""
from view.widgets.datepicker import DateEntry, DatePickerPopup
from view.widgets.euro_entry import EuroEntry
from view.widgets.filter_bar import FilterBar
from view.widgets.form_error import FormError
from view.widgets.history_tree import HistoryTree
from view.widgets.icon_button import IconButton
from view.widgets.debt_strip import DebtStrip
from view.widgets.multi_select import MultiSelectDropdown
from view.widgets.pager import Pager
from view.widgets.popups import (ask_confirm, ask_edit_subcategory, ask_debt_repayment,
                                 ask_new_subcategory,
                                 ask_text, call_with_confirmation, handle_save_result,
                                 notify_result, show_message, show_toast)
from view.widgets.wallet_picker import WalletPicker
from view.widgets.tooltip import Tooltip
from view.widgets.mini_bars import MiniBars
from view.widgets.expense_amount_fields import ExpenseAmountFields
from view.widgets.recurring_dialog import RecurringDialog
from view.widgets.csv_import_dialog import CsvImportDialog
from view.widgets.taxonomy_dialog import ManageCategoriesDialog, ManageSourcesDialog
from view.widgets.onboarding_wizard import OnboardingWizard
from view.widgets.about_dialog import AboutDialog
