"use client";
import type { ReactElement } from "react";
import NextLink from "next/link";
import { Controller } from "react-hook-form";
import { Alert,Box,Button,Divider,LinearProgress,Paper,Stack,TextField,Typography } from "@mui/material";
import { useProjectCreateForm } from "../../forms/create-project";
import { videoTypes } from "../../models/project";
import { DescriptionGenerator } from "../DescriptionGenerator";
import { ReferenceImageGenerator } from "../ReferenceImageGenerator";
/** Render the movie brief form while its feature hook owns validation and upload state. */
export function ProjectCreateForm(): ReactElement {
 const {form,submit,preview,hasImage,progress,pending,error,retrying}=useProjectCreateForm();
 return <Stack spacing={3}><Box><Button component={NextLink} href="/projects" variant="outlined" disabled={pending}>← Back to projects</Button></Box><Box><Typography component="h1" variant="h4">Create a movie project</Typography><Typography color="text.secondary" sx={{mt:1}}>Give your story a home. Add a brief, choose your settings, and set the visual direction.</Typography></Box><Paper sx={{p:{xs:3,md:4},maxWidth:840,width:"100%"}}><Stack component="form" onSubmit={submit} spacing={3} noValidate>
  <Typography component="h2" variant="h6">Project brief</Typography>
  {error&&<Alert severity="error">{error}</Alert>}
  <TextField label="Title" {...form.register("title")} error={Boolean(form.formState.errors.title)} helperText={form.formState.errors.title?.message} disabled={pending}/>
  <TextField label="Description" {...form.register("description")} multiline minRows={3} error={Boolean(form.formState.errors.description)} helperText={form.formState.errors.description?.message} disabled={pending}/>
      <DescriptionGenerator disabled={pending} onSelect={description=>form.setValue("description",description,{shouldValidate:true,shouldDirty:true})}/>
  <Divider/><Typography component="h2" variant="h6">Movie settings</Typography>
  <TextField slotProps={{htmlInput:{inputMode:"decimal"}}} label="Duration in seconds" {...form.register("duration_seconds")} error={Boolean(form.formState.errors.duration_seconds)} helperText={form.formState.errors.duration_seconds?.message} disabled={pending}/>
  <TextField label="Language" {...form.register("language")} error={Boolean(form.formState.errors.language)} helperText={form.formState.errors.language?.message} disabled={pending}/>
  <TextField select label="Video type" {...form.register("video_type")} disabled={pending} defaultValue="" slotProps={{select:{native:true},inputLabel:{shrink:true}}} error={Boolean(form.formState.errors.video_type)} helperText={form.formState.errors.video_type?.message ?? "Choose how your story will be told."}><option value="" disabled>Select a video type</option>{Object.entries(videoTypes).map(([value,label])=><option key={value} value={value}>{value}: {label}</option>)}</TextField>
  <Divider/><Typography component="h2" variant="h6">Visual direction</Typography>
  <Typography>Provide one image showing the characters and environment. JPEG, PNG or static WebP; up to 20 MiB and 40 million pixels.</Typography>
  <Controller name="image" control={form.control} render={({field})=><><label htmlFor="reference-image">Reference image</label><input style={{width:"100%",padding:16,border:"1px dashed #3a4552",borderRadius:8,background:"#1d242c",color:"#e7edf3"}} id="reference-image" type="file" accept="image/jpeg,image/png,image/webp" disabled={pending} onBlur={field.onBlur} ref={field.ref} onChange={event=>field.onChange(event.target.files?.[0])}/></>}/>
  {form.formState.errors.image&&<Typography color="error">{form.formState.errors.image.message}</Typography>}
  {/* Local original-file preview deliberately bypasses shared image optimization. */}
  {/* eslint-disable-next-line @next/next/no-img-element */}
  <img ref={preview} alt="Selected reference" hidden={!hasImage} style={{maxWidth:"100%",maxHeight:320,objectFit:"contain"}}/>
  <ReferenceImageGenerator disabled={pending} onSelect={file=>form.setValue("image",file,{shouldValidate:true,shouldDirty:true})}/>
  {pending&&<><LinearProgress variant="determinate" value={progress}/><Typography role="status">{progress<100?`Transferring image: ${progress}%`:"Validating and confirming image storage…"}</Typography></>}
  <Divider/><Stack direction="row" spacing={2} sx={{ justifyContent: "flex-end" }}><Button component={NextLink} href="/projects" disabled={pending}>Cancel</Button><Button type="submit" variant="contained" disabled={pending}>{pending?"Saving…":retrying&&error?"Retry":"Create project"}</Button></Stack>
 </Stack></Paper></Stack>;
}
