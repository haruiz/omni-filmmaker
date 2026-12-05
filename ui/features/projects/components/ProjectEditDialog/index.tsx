"use client";
import { Alert, Button, Dialog, DialogContent, DialogTitle, Stack, TextField, Typography } from "@mui/material";
import { Controller } from "react-hook-form";
import { videoTypes, type MovieProject } from "../../models/project";
import { useProjectEditForm } from "../../forms/edit-project";
import { ImageFilePreview } from "../ImageFilePreview";
import { DescriptionGenerator } from "../DescriptionGenerator";
import { ReferenceImageGenerator } from "../ReferenceImageGenerator";

/** Edit future production inputs while preserving all previous attempts and assets. */
export function ProjectEditDialog({project,onClose}:{project:MovieProject;onClose:()=>void}) {
  const {form,submit,preview,pending,error}=useProjectEditForm(project,onClose);
  return <Dialog open onClose={pending?undefined:onClose} fullWidth maxWidth="md" aria-labelledby="edit-project-title">
    <DialogTitle id="edit-project-title">Edit video inputs</DialogTitle>
    <DialogContent><Stack component="form" onSubmit={submit} spacing={3} sx={{pt:1}} noValidate>
      <Typography>Update the brief or reference before making another video. Saved changes will require a new screenplay review. Previous attempts and videos are kept.</Typography>
      {error&&<Alert severity="error">{error}</Alert>}
      <TextField label="Description" multiline minRows={3} disabled={pending} {...form.register("description")} error={Boolean(form.formState.errors.description)} helperText={form.formState.errors.description?.message}/>
      <DescriptionGenerator disabled={pending} onSelect={description=>form.setValue("description",description,{shouldValidate:true,shouldDirty:true})}/>
      <TextField label="Duration in seconds" disabled={pending} {...form.register("duration_seconds")} slotProps={{htmlInput:{inputMode:"decimal"}}} error={Boolean(form.formState.errors.duration_seconds)} helperText={form.formState.errors.duration_seconds?.message}/>
      <TextField label="Language" disabled={pending} {...form.register("language")} error={Boolean(form.formState.errors.language)} helperText={form.formState.errors.language?.message ?? "Spoken language for narration and dialogue."}/>
      <TextField select label="Video type" disabled={pending} {...form.register("video_type")} slotProps={{select:{native:true},inputLabel:{shrink:true}}} error={Boolean(form.formState.errors.video_type)} helperText={form.formState.errors.video_type?.message ?? "Choose how your story will be told."}>{Object.entries(videoTypes).map(([value,label])=><option key={value} value={value}>{value}: {label}</option>)}</TextField>
      <Controller name="image" control={form.control} render={({field})=><><Typography component="label" htmlFor="replacement-image">Upload a replacement image (optional)</Typography><input id="replacement-image" type="file" accept="image/jpeg,image/png,image/webp" disabled={pending} ref={field.ref} onBlur={field.onBlur} onChange={event=>field.onChange(event.target.files?.[0])}/></>}/>
      {form.formState.errors.image&&<Alert severity="error">{form.formState.errors.image.message}</Alert>}
      <ImageFilePreview file={preview} fallback={`${project.reference_image.preview_path}?revision=${project.revision}`} alt={preview?"Replacement reference":"Current reference"}/>
      {preview&&<Button type="button" disabled={pending} onClick={()=>form.setValue("image",undefined)}>Keep current image</Button>}
      <ReferenceImageGenerator disabled={pending} onSelect={file=>form.setValue("image",file,{shouldValidate:true,shouldDirty:true})}/>
      <Stack direction="row" spacing={2} sx={{justifyContent:"flex-end"}}><Button type="button" disabled={pending} onClick={onClose}>Cancel</Button><Button type="submit" variant="contained" disabled={pending}>{pending?"Saving changes…":"Save changes"}</Button></Stack>
    </Stack></DialogContent>
  </Dialog>;
}
