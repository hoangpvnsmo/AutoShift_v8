<script setup lang="ts">
import { computed, ref } from "vue";
import type { Board, Preview } from "../../types";
import Modal from "../Modal.vue";
import ChangeList from "./ChangeList.vue";
const props = defineProps<{
  board: Board;
  preview: Preview;
  title: string;
  error: string;
  busy: boolean;
}>();
const emit = defineEmits<{ close: []; confirm: [accept: boolean] }>();
const accepted = ref(false);
const blockers = computed(() =>
  props.preview.checks.issues.some((x) => x.level === "block"),
);
const name = (id: number) =>
  props.board.employees.find((p) => p.id === id)?.name || String(id);
</script>
<template>
  <Modal :title="title" wide @close="emit('close')">
    <p>
      Tháng {{ board.month }} · {{ board.employees.length }} người ·
      {{ preview.changes.length }} ô thay đổi
    </p>
    <ChangeList :board="board" :items="preview.changes" />
    <p v-if="preview.waiting?.length">
      Cần xác nhận từ {{ preview.waiting.map(name).join(", ") }}.
    </p>
    <p v-if="!preview.checks.issues.length" class="inline-note">
      Không có lỗi theo quy tắc vận hành hiện tại.
    </p>
    <div v-else class="op-issues">
      <p
        v-for="x in preview.checks.issues"
        :class="{ 'error-message': x.level === 'block' }"
      >
        {{ x.day }} {{ x.shift ? "· Ca " + x.shift : "" }} · {{ x.message }}
      </p>
    </div>
    <label
      v-if="!blockers && preview.checks.issues.length"
      class="checkbox-line"
      ><input type="checkbox" v-model="accepted" />Đã xem và chấp nhận cảnh
      báo</label
    >
    <div v-if="error" class="error-message">{{ error }}</div>
    <div class="dialog-footer">
      <button class="button" @click="emit('close')">Hủy</button
      ><button
        class="button primary"
        :disabled="
          busy || blockers || (!!preview.checks.issues.length && !accepted)
        "
        @click="emit('confirm', accepted)"
      >
        Xác nhận
      </button>
    </div>
  </Modal>
</template>
