<script setup lang="ts">
import { ref, computed } from "vue";
import { api } from "../../api";
import { codeLabels, codeText, notify } from "../../state";
import type { Board, PickedCell } from "../../types";
import Modal from "../Modal.vue";
const props = defineProps<{ board: Board; cell: PickedCell }>();
const emit = defineEmits(["close", "saved"]);
const existing = props.board.registrations.find(
  (r) => r.day === props.cell.day && r.employee_id === props.cell.employee_id,
);
const code = ref(existing?.code || "BKD");
const note = ref(existing?.note || "");
const from = ref(props.cell.day),
  until = ref(props.cell.day);
const person = props.board.employees.find(
  (p) => p.id === props.cell.employee_id,
)!;
const error = ref(""),
  busy = ref(false);
const needNote = computed(() => code.value === "CT" || code.value === "DT");
const count = computed(
  () => 1 + (Date.parse(until.value) - Date.parse(from.value)) / 86400000,
);
async function save(remove = false) {
  busy.value = true;
  error.value = "";
  try {
    await api("/months/" + props.board.month + "/registrations", "POST", {
      ...props.cell,
      day: from.value,
      until: until.value,
      code: remove ? "DELETE" : code.value,
      note: needNote.value ? note.value.trim() : "",
      revision: props.board.revision,
    });
    notify(
      remove
        ? "Đã xóa đăng ký."
        : "Đã lưu đăng ký cho " + count.value + " ngày.",
    );
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <Modal :title="'Đăng ký · ' + person.name" @close="emit('close')">
    <form @submit.prevent="save()">
      <div class="form-grid">
        <label
          >Từ ngày<input
            type="date"
            required
            v-model="from"
            :min="board.days[0].date"
            :max="board.days.at(-1)?.date"
        /></label>
        <label
          >Đến ngày<input
            type="date"
            required
            v-model="until"
            :min="from"
            :max="board.days.at(-1)?.date"
        /></label>
      </div>
      <div class="op-options">
        <button
          v-for="k in ['BKD', 'CT', 'DT']"
          type="button"
          :class="['button', code === k ? 'primary' : '']"
          @click="code = k as typeof code"
        >
          {{ codeText(k) }} · {{ codeLabels[k] }}
        </button>
      </div>
      <label v-if="needNote"
        >{{ code === "CT" ? "Nội dung công tác" : "Nội dung đào tạo" }} *<input
          required
          maxlength="300"
          v-model="note"
          placeholder="Nhập nội dung đăng ký"
      /></label>
      <p v-if="count > 1" class="form-hint">
        Áp dụng cho toàn bộ khoảng ngày, thay thế đăng ký đã có.
      </p>
      <div v-if="error" class="error-message">{{ error }}</div>
      <div class="dialog-footer">
        <button
          v-if="existing"
          type="button"
          class="button danger"
          :disabled="busy || !(count > 0)"
          @click="save(true)"
        >
          Xóa đăng ký
        </button>
        <button type="button" class="button" @click="emit('close')">Hủy</button>
        <button
          class="button primary"
          :disabled="busy || !(count > 0) || (needNote && !note.trim())"
        >
          Đăng ký {{ count > 1 ? count + " ngày" : "" }}
        </button>
      </div>
    </form></Modal
  >
</template>
