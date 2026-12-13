<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from "vue";
import { Play, Send, RotateCcw } from "lucide-vue-next";
import { api, downloadExcel } from "../api";
import { state, fail, notify, refreshJobs, navigate, dateText } from "../state";
import type { Job, MonthView, Index } from "../types";
import ObjectiveReport from "../components/ObjectiveReport.vue";
import Modal from "../components/Modal.vue";
import MonthPicker from "../components/MonthPicker.vue";
import RepairRegistrations from "../components/operations/RepairRegistrations.vue";
const data = ref<MonthView>(),
  job = ref<Job>(),
  busy = ref(false),
  repairDialog = ref(false),
  coreRepair = ref(false);
const mode = ref<"planning" | "latest" | "repair">("planning"),
  confirm = ref<"preview" | "withdraw" | null>(null),
  error = ref("");
const running = computed(() =>
  state.jobs.some((j) => ["running", "queued"].includes(j.status)),
);
const results = computed(() =>
  state.jobs.filter(
    (j) => j.month === state.month && j.status === "succeeded" && j.result_id,
  ),
);
const source = computed(() => !job.value);
const view = computed(() => (source.value ? "latest" : "repair"));
let seq = 0;
const syncFailed = ref(false);
async function load(background = false) {
  const n = ++seq;
  const params = new URLSearchParams({ view: mode.value });
  // Keep an open comparison intact even when a colleague edits a registration.
  const requested = background ? job.value?.id : state.resultJobId;
  if (requested && mode.value !== "latest")
    params.set("job_id", String(requested));
  try {
    const row = await api<MonthView>("/months/" + state.month + "?" + params);
    if (n !== seq) return;
    const detail = row.repair_job_id
      ? await api<Job>("/jobs/" + row.repair_job_id)
      : undefined;
    if (n !== seq) return;
    if (background && (confirm.value || repairDialog.value)) {
      confirm.value = null;
      repairDialog.value = false;
      notify(
        "Dữ liệu tháng vừa thay đổi. Kiểm tra lại trước khi tiếp tục.",
        true,
      );
    }
    data.value = row;
    job.value = detail;
    syncFailed.value = false;
  } catch (e) {
    if (n !== seq) return;
    if (background) syncFailed.value = true;
    else {
      data.value = undefined;
      fail(e);
    }
  }
}
function chooseView(next: "latest" | "repair") {
  state.resultJobId = null;
  mode.value = next;
}
watch(
  () => state.month,
  () => {
    mode.value = "planning";
  },
);
watch(
  () => state.resultJobId,
  (id) => {
    if (id) mode.value = "repair";
  },
);
watch(
  () => [state.month, state.refresh, state.resultJobId, mode.value],
  () => {
    confirm.value = null;
    repairDialog.value = false;
    data.value = undefined;
    job.value = undefined;
    load();
  },
  { immediate: true },
);
let polling = false;
let timer: number | undefined;
async function poll() {
  if (polling || busy.value || !data.value) return;
  polling = true;
  const n = seq;
  try {
    const index = await api<Index>("/operations/index");
    if (n !== seq || busy.value || !data.value) return;
    const revision =
      index.months.find((row) => row.month === state.month)?.revision ?? 0;
    if (revision !== data.value.state.operation_revision) await load(true);
    else syncFailed.value = false;
  } catch {
    if (n === seq) syncFailed.value = true;
  } finally {
    polling = false;
  }
}
onMounted(() => {
  timer = window.setInterval(poll, 5000);
});
onBeforeUnmount(() => {
  seq++;
  window.clearInterval(timer);
});
async function act() {
  if (!confirm.value || !data.value) return;
  const action = confirm.value;
  busy.value = true;
  error.value = "";
  try {
    await api("/months/" + state.month + "/action", "POST", {
      action,
      expected_job_id: job.value?.id || null,
      revision: data.value.state.operation_revision,
    });
    notify(
      action === "preview"
        ? "Đã công bố tạm ở Lịch dự kiến."
        : "Đã thu hồi và khôi phục nguồn tính toán.",
    );
    chooseView("latest");
    state.refresh++;
    if (action === "preview") navigate("proposed");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function startRepair() {
  busy.value = true;
  try {
    const result = await api<{ id: number }>("/jobs", "POST", {
      workflow: coreRepair.value ? "tet_repair" : "repair",
      year: state.year,
      month: state.month,
    });
    state.resultJobId = null;
    mode.value = "planning";
    await refreshJobs();
    // The worker can finish before JobMonitor first sees it running.
    if (state.jobs.some((j) => j.id === result.id && j.status === "succeeded"))
      state.refresh++;
    repairDialog.value = false;
    notify(`Đã bắt đầu repair #${result.id}. Theo dõi tiến trình ở phía trên.`);
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="page">
    <div class="panel schedule-panel">
      <div class="panel-toolbar">
        <h2>Kế hoạch tháng</h2>
        <MonthPicker all-years />
        <button class="button" @click="navigate('settings')">Cấu hình</button>
        <button
          class="button push-right"
          @click="
            coreRepair = true;
            repairDialog = true;
          "
          :disabled="
            busy ||
            syncFailed ||
            running ||
            !data?.version_id ||
            !!data.state.current
          "
        >
          Repair Tết
        </button>
        <button
          class="button primary"
          @click="
            coreRepair = false;
            repairDialog = true;
          "
          :disabled="
            busy ||
            syncFailed ||
            running ||
            !data?.version_id ||
            !!data.state.current
          "
        >
          <Play :size="15" />Chạy repair
        </button>
      </div>
      <template v-if="data">
        <div class="panel-toolbar">
          <button
            :class="['button', { primary: source }]"
            @click="chooseView('latest')"
          >
            Lịch nguồn
          </button>
          <button
            :class="['button', { primary: !source }]"
            @click="chooseView('repair')"
            :disabled="!data.state.draft_job_id"
          >
            Kết quả Repair
          </button>
          <select
            v-if="!source && results.length"
            aria-label="Chọn phương án Repair"
            :value="job?.id"
            @change="
              state.resultJobId = Number(
                ($event.target as HTMLSelectElement).value,
              )
            "
          >
            <option v-for="j in results" :value="j.id">
              #{{ j.id }} · {{ dateText(j.created_at) }}
            </option>
          </select>
          <button
            class="button"
            :disabled="!data.version_id"
            @click="downloadExcel(state.month, view, job?.id).catch(fail)"
          >
            Xuất Excel
          </button>
          <span
            v-if="job || data.registrations.length"
            class="muted repair-key"
          >
            {{
              job
                ? "Trên · trước Repair / Dưới · sau Repair"
                : "Trên · lịch nguồn / Dưới · đăng ký"
            }}
          </span>
          <template v-if="!data.state.current">
            <button
              v-if="data.state.can_withdraw"
              class="button danger push-right"
              @click="
                error = '';
                confirm = 'withdraw';
              "
            >
              <RotateCcw :size="15" />Thu hồi công bố tạm
            </button>
            <button
              v-if="job && !job.applied"
              :disabled="data.registrations_changed || syncFailed"
              class="button primary"
              @click="
                error = '';
                confirm = 'preview';
              "
            >
              <Send :size="15" />Công bố tạm
            </button>
          </template>
        </div>
        <div v-if="data.state.current" class="inline-note">
          Tháng đã công bố chính thức. Thu hồi tại Lịch dự kiến nếu cần lập lại.
        </div>
        <div v-else-if="data.state.published_id" class="inline-note">
          Đã chọn Repair
          {{
            data.state.source_job
              ? "#" + data.state.source_job
              : "trước nâng cấp"
          }}
          làm nguồn tính toán.
        </div>
        <div v-if="syncFailed" class="inline-note warning-note" role="status">
          Chưa đồng bộ được đăng ký. Hệ thống sẽ tự thử lại.
        </div>
        <div
          v-if="data.registrations_changed && !data.state.current"
          class="inline-note warning-note"
          role="status"
        >
          Đăng ký đã thay đổi. Chạy lại Repair trước khi công bố tạm.
          <button v-if="job" class="button" @click="chooseView('latest')">
            Xem đăng ký mới
          </button>
        </div>
        <ObjectiveReport v-if="job?.report" :report="job.report" />
        <div v-if="data.statistics_warning" class="inline-note warning-note">
          {{ data.statistics_warning }}
        </div>
        <RepairRegistrations :data="data" :result="!!job" />
      </template>
    </div>
    <Modal
      v-if="confirm"
      :title="confirm === 'preview' ? 'Công bố tạm' : 'Thu hồi công bố tạm'"
      @close="confirm = null"
    >
      <p v-if="confirm === 'preview'">
        Dùng phương án #{{ job?.id }} làm nguồn tính toán, đóng đăng ký và
        chuyển bản sao sang Lịch dự kiến?
      </p>
      <p v-else>
        Khôi phục lịch tính toán trước lần công bố tạm. Các thay đổi dự kiến và
        file lãnh đạo vẫn còn trong lịch sử.
      </p>
      <p class="error-message" v-if="error">{{ error }}</p>
      <div class="dialog-footer">
        <button class="button" @click="confirm = null">Hủy</button
        ><button class="button primary" :disabled="busy" @click="act">
          Xác nhận
        </button>
      </div></Modal
    >
    <Modal
      v-if="repairDialog"
      title="Chạy repair tháng"
      @close="repairDialog = false"
    >
      <p>
        Repair <strong>{{ state.month }}</strong> với
        <strong>{{ data?.registrations.length || 0 }} đăng ký</strong>. Lịch
        công bố hiện tại được giữ trong lúc chạy.
      </p>
      <label class="checkbox-line"
        ><input v-model="coreRepair" type="checkbox" />Cân ngày lõi lễ đã khai
        báo</label
      >
      <p class="form-hint">
        Thông số chạy và thứ tự mục tiêu lấy từ tab Cấu hình. Thời
        gian đã qua và các ô khóa được backend bảo vệ.
      </p>
      <div class="dialog-footer">
        <button class="button" @click="repairDialog = false">Để sau</button
        ><button class="button primary" :disabled="busy" @click="startRepair">
          <Play :size="15" />Bắt đầu repair
        </button>
      </div>
    </Modal>
  </section>
</template>
<style scoped>
.repair-key {
  font-size: 0.85rem;
}
</style>
