export type TrainerBranchAssignments = Readonly<Record<number, readonly number[]>>;

export interface TrainerSelection {
  trainer_id: number | null;
  trainer: string;
}

export function trainersForBranch<T extends { id: number }>(
  trainers: readonly T[],
  branchId: number | null,
  assignments: TrainerBranchAssignments,
): T[] {
  if (branchId === null) return [];
  return trainers.filter((trainer) => assignments[trainer.id]?.includes(branchId));
}

export function trainerIsAssignedToBranch(
  trainerId: number | null,
  branchId: number | null,
  assignments: TrainerBranchAssignments,
): boolean {
  return trainerId !== null && branchId !== null && (assignments[trainerId]?.includes(branchId) ?? false);
}

export function selectionAfterBranchChange(
  selection: TrainerSelection,
  currentBranchId: number | null,
  nextBranchId: number | null,
  assignments: TrainerBranchAssignments,
): TrainerSelection {
  if (currentBranchId === nextBranchId) return selection;
  if (trainerIsAssignedToBranch(selection.trainer_id, nextBranchId, assignments)) return selection;
  return { trainer_id: null, trainer: "" };
}
